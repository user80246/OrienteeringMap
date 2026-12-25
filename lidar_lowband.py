# -*- coding: utf-8 -*-
"""点云低带层（L3，v6.42）——植被辨别体系 v1.6 的引擎实现。

体系定位（`reference/vegetation-identification-system-v1.6-2026-11-18.md`）：
可跑性由 0.3–2 m「身体带」的占据决定，不由冠层覆盖决定。原始点云
的低带回波是整条等级链上最接近目标变量的遥感证据（裁决规则 1：
身高带实测 > 伴生推断 > 冠形代理）。本模块把 City of Vancouver
LiDAR 2022 复跑（`reference/lowband-city2022-rerun-2026-11-17.md`）
定值落成三件生产行为：

1. **410 候选生成**（检出层）：格级 `lb_share_c3` ≥ 0.06 出候选、
   ≥ 0.10 标高置信；候选只进实勘清单与诊断图，**不直接定级**
   （410 要有正面证据、候选须实勘/佐证定案）。无厂商分类的云以
   高度带口径 `lb_share` 平行代行（工作点 0.055 / 0.113）。
   绝对密度门限已退役（随云密度漂移，见 vegetation-db 规则
   `cand410_absolute_density_retired`）。
2. **默认级由林分低带占用设定**（C1，2026-11-18 批准）：无先验
   点火、无实勘覆盖的林冠面，默认级按林分聚合的低带份额落档
   （405 / 406 / 408 三档阶梯）；低带与结构级差 ≥2 档时低带胜
   （证据层级序），差 1 档且低带在决定区时倾斜一档，居中区只
   记「406/408 未定对」立项核对。先验已点火或实勘已覆盖的面
   只标注、不改级（低带与先验冲突时立项）。
3. **地面回波门**：林分地面点密度 < 0.15/m² → 低带读数不可信，
   该面低带标未知、不裁决（2022 云下仅约 2.2% 单元，罕见空洞
   标记口径）。

特征协议与复跑逐字一致（stageBC/features2022）：DTM = class 2
的 3 m 格最小高 + 近邻填洞 + 3×3 平滑；归一化高度 h = z − DTM
（双线性采样）；1 m 计数格 band（0.3 ≤ h ≤ 2.0、不限类）、tot
（全部点）、gnd（class 2）、band_c3（class 3、不限高）；3 m 格
band3 与 maxh。`lb_share_c3` = band_c3 / tot（逐单位汇总后相除）。

数据源（按序）：
- 环境变量 `ORIMAP_LIDAR_NPZ`：预计算特征格 npz + 同名 .json
  边车（{lat0, lon0, g_half, d_half, d_step}）——校准帧/回归用；
- 环境变量 `ORIMAP_LIDAR_DIR`：LAS/LAZ 瓦片目录（假定 NAD83
  UTM，带号按图心经度推），与图框相交的瓦片流式读入现算。
两者皆无或不覆盖图框 → 返回 None，引擎行为与 v6.41 完全一致。

坐标：内部栅格一律真北 (e, n) 米制（相对图心）；引擎图面坐标
带磁偏角旋转，进出本模块时按 proj 的 decl 互转。
"""

import json
import math
import os
from pathlib import Path

import numpy as np

import governance as _gov

BAND_LO, BAND_HI = 0.3, 2.0          # 身体带（m）
GND_GATE = 0.15                      # 地面回波门（pts/m²）
COVER_MIN = 0.80                     # 林分内有点格覆盖率下限
# 410 候选门（v1.6 定值；c3 口径为主、高度带口径为平行代行）
GATE410_C3, GATE410_C3_HI = 0.06, 0.10
GATE410_HB, GATE410_HB_HI = GATE410_C3, GATE410_C3_HI  # share is c3-equivalent after basis conversion
CAND_CELL = 9.0                      # 候选检出格（m）
CAND_MIN_CELLS = 2                   # 候选最小连通格数（≈162 m²）
# 【T-1 登记，2026-11-20】此为检出层工序门（单格
# 81 m² 候选多为噪声），不是图面最小面积规则（分
# 层表见 CARTOGRAPHY-CHECKLIST「最小面积分表
# （T-1）」）。与 R4 D13「检出全保留」的张力在
# 案：降到 1 格须先有噪声率实测，维持待议。
# 默认级阶梯（林分 lb_share 口径；块中位 405=0.022 / 406=0.025 /
# 408=0.063 定标，405/406 界为名义界、证据注记里标明）
LADDER_406 = 0.028                   # ≥ 此值出 405 区
LADDER_408 = 0.045                   # ≥ 此值入 408 区
DECISIVE_405 = 0.020                 # ≤ 此值决定性 405
DECISIVE_408 = 0.055                 # ≥ 此值决定性 408
# 分布定级（v6.43）：阶梯门限本是 27 m 地块尺度定标——林分定级
# 改在同尺度上做：林分内 27 m 块逐块分区、按主导区落档；整林分
# 聚合份额只作小林分（块数不足）的回退口径。第五轮验证确诊：
# 聚合份额在大林分上向中间集中、系统性上推 408（KEW 405 召回
# 12%→3%）；9 m 格级份额重叠过重（最优切分 BA 仅 0.63–0.66），
# 故不用格级分区。
BLOCK27 = 27.0                       # 分布定级块边长（m）
DIST_MIN_BLOCKS = 4                  # 林分块数 ≥ 此值走分布定级
SEG_MIN_BLOCKS = 6                   # 林分细分最低块数
SEG_FRAC = 0.30                      # 低区与高区各占 ≥ 此比例才细分
SEG_MIN_CLUSTER = 2                  # 细分簇最低块数（≈1458 m²）
SEG_ABS_CLUSTER = 4                  # 绝对簇门：少数区成簇 ≥ 此块数
                                     # （≈2900 m² 可制图面）即可作种子，
                                     # 不受占比门限制——巨型林分里少数
                                     # 区占比天然低（KEW 整帧低区 21%）
PLURALITY_DECISIVE = 0.60            # 主导区占比 ≥ 此值视为决定性

# lb_share basis conversion (generic, frozen 2026-12-20).
# Ladder/candidate thresholds were calibrated on class-3 share
# (band_c3/tot, CoV 2022).  Applying them raw to height-band share
# (band/tot, no class 3, e.g. LidarBC) is a changed feature
# definition: numerator and denominator both drift.  Conversion
# anchors below are quantile-equivalent thresholds measured ONLY
# on overlap ground where both bases exist (QE+KEW CoV 2022,
# forest blocks mid>=2/m2, 27 m; 9 m anchors within 0.005):
# c3 thr 0.020/0.028/0.045/0.055/0.100 <-> hb 0.039/0.049/
# 0.071/0.082/0.128.  Never fit on a blind site.  Raw hb share
# is preserved as lb_share_hb_raw for disclosure.
HB_TO_C3_ANCHORS = ((0.0,0.0),(0.0394,0.020),(0.0494,0.028),
                    (0.0707,0.045),(0.0822,0.055),(0.1281,0.100))

def hb_share_to_c3eq(share):
    """Height-band lb_share -> class-3-equivalent share (piecewise
    linear on frozen QE+KEW quantile anchors; scalar or ndarray)."""
    xs=[a for a,_ in HB_TO_C3_ANCHORS]; ys=[b for _,b in HB_TO_C3_ANCHORS]
    if isinstance(share, np.ndarray):
        out=np.interp(np.nan_to_num(share,nan=0.0), xs, ys)
        # extrapolate beyond last anchor with last segment slope
        slope=(ys[-1]-ys[-2])/(xs[-1]-xs[-2])
        out=np.where(share>xs[-1], ys[-1]+(share-xs[-1])*slope, out)
        return np.where(np.isnan(share), np.nan, out)
    if share is None or (isinstance(share,float) and math.isnan(share)):
        return share
    if share<=xs[-1]:
        return float(np.interp(share,xs,ys))
    slope=(ys[-1]-ys[-2])/(xs[-1]-xs[-2])
    return ys[-1]+(share-xs[-1])*slope


# ---- green_ground 身份地面证据（2026-12-20 收紧）----
# 病灶：green_ground 身份此前只凭冬照 VEGD（深绿/粗糙植被色）
# 成面——那是冠层读数，冠下草坪同样读 VEGD；身份一旦成立又
# 带 406 下限，冠层读数被放大成地面减速（QE 影像恢复后
# green_ground 27.6k→64.6k m²、406 过涂、绿 IoU 0.314→0.262）。
# 收紧口径（通用机制，阈值全部复用既有定值、不新造）：
# VEGD 格须有地面层佐证才认 green_ground 身份——15 m 窗
# lb_share（c3 口径，高度带口径经 hb_share_to_c3eq 换算）
# ≥ LADDER_406（既有阶梯「出 405 区」界，与身份 406 下限
# 同一语义）。地面回波密度 < GND_GATE（既有地面门）处证据
# 缺席≠证据为负：保留身份并记 unknown，不因遮蔽清掉真灌木。
# 地面采样充足而份额不足者判冠层读数，不落 green_ground，
# 地面身份交回下层（草坪/林地判级无 406 下限）。SOIL 是裸土
# 地面读数，不走本门。无低带格时调用方公告降级、保留旧口径。
GG_GROUND_WIN_M = 15.0


def ground_identity_evidence(grid, EX, EY):
    """引擎 XY 格坐标 (EX, EY) -> 地面证据掩膜 dict。

    keep: 身份可保留（佐证通过或证据缺席）；sampled: 地面
    采样充足可裁决；share: c3 等效 lb_share（15 m 窗）。
    grid 为 None 返回 None（调用方须公告，不得静默）。"""
    if grid is None:
        return None
    from scipy import ndimage as _ndi_gg
    num = grid.band_c3 if (getattr(grid, "has_c3", False)
                           and getattr(grid, "band_c3", None)
                           is not None) else grid.band
    win = int(GG_GROUND_WIN_M)
    num_s = _ndi_gg.uniform_filter(
        np.asarray(num, dtype=np.float32), win, mode="constant")
    den_s = _ndi_gg.uniform_filter(
        np.asarray(grid.tot, dtype=np.float32), win,
        mode="constant")
    gnd_s = _ndi_gg.uniform_filter(
        np.asarray(grid.gnd, dtype=np.float32), win,
        mode="constant")
    with np.errstate(invalid="ignore", divide="ignore"):
        share_g = np.where(den_s > 0, num_s / np.maximum(den_s, 1e-9),
                           np.nan)
    if not (getattr(grid, "has_c3", False)
            and getattr(grid, "band_c3", None) is not None):
        share_g = hb_share_to_c3eq(share_g)
    # 引擎 XY -> 真北 EN（同 LowBandGrid.to_en 公式，向量化）
    e = EX * grid._cos + EY * grid._sin
    n = -EX * grid._sin + EY * grid._cos
    g = float(grid.g_half)
    ix = np.floor(e + g).astype(int)
    iy = np.floor(g - n).astype(int)
    inside = (ix >= 0) & (ix < share_g.shape[1]) & \
        (iy >= 0) & (iy < share_g.shape[0])
    ixc = np.clip(ix, 0, share_g.shape[1] - 1)
    iyc = np.clip(iy, 0, share_g.shape[0] - 1)
    share = share_g[iyc, ixc]
    gnd_d = gnd_s[iyc, ixc]
    sampled = inside & (gnd_d >= GND_GATE) & np.isfinite(share)
    keep = (~sampled) | (share >= LADDER_406)
    return {"keep": keep, "sampled": sampled, "share": share,
            "win_m": GG_GROUND_WIN_M, "thr": LADDER_406,
            "gnd_gate": GND_GATE}


# kind ↔ 速度档（保留可见性家族：407/409 是 406/408 的高可见变体）
_RUNG = {"forest": 405, "veg_slow": 406, "under_slow": 406,
         "veg_walk": 408, "under_fight": 408, "veg_fight": 410}
_RUNG_IDX = {405: 0, 406: 1, 408: 2, 410: 3}
_KIND_FOR = {("forest", 405): "forest", ("forest", 406): "veg_slow",
             ("forest", 408): "veg_walk", ("forest", 410): "veg_fight",
             ("under", 406): "under_slow", ("under", 408): "under_fight"}


def _family(kind):
    return "under" if kind.startswith("under") else "forest"


def _kind_for(kind, rung):
    fam = _family(kind)
    if fam == "under" and rung <= 405:
        rung = 406                    # under 家族最轻档即 406 级
    return _KIND_FOR.get((fam, rung), kind)


# ---- 陡岸密植通则（v6.52 临摹，QE 停车场南缘带实证）----
# 成图把台地/停车场边缘的成线密植带画深绿（408）：这类
# 带的低带占用常弱（冠层遮蔽＋带窄），证据在地形与冠层
# 本身——坡面上的连续冠层对跑者就是减速带。平地大冠仍
# 按城市规则不给绿（坡度门把关）；低带已实测开阔（覆盖
# 足且 share 近零）的面不推翻实测。面级标定（QE 实测）：
# 南缘带三面 slope_mean 0.16–0.47、canopy_frac ≥0.98；
# 平地草坪面 slope_mean <0.05。
BANK_SLOPE_MEAN = 0.15
BANK_CANOPY_FRAC = 0.90
# 60 m²：岸带经簇化后多碎成 60–460 m² 小簇（七稿实测），
# 200 m² 门把整条带漏在门外；60 仍排除碎屑点。
# 【T-1 登记，2026-11-20】此为证据可靠性工序门
# （岸带面另有坡度/冠层双证据门把关），不是图面
# 最小面积规则（分层表见 CARTOGRAPHY-CHECKLIST
# 「最小面积分表（T-1）」）；与 M3 森林实务 64 m²
# 的 4 m² 差为审计 M-4 在案项，本门维持待议。
BANK_MIN_AREA = 60.0


def _bank_mask(grid, slope_min, dilate):
    """岸带掩膜：坡度 ≥slope_min 且有冠层的 3 m 格；dilate
    时 1 格膨胀补孔后再与冠层掩膜相与（旧生产口径）。"""
    from scipy import ndimage as _ndi
    slope = _slope3_grid(grid)
    mh = grid.maxh3
    if slope is None or mh is None:
        return None
    mask = (slope >= slope_min) & (mh >= CANOPY_MIN_H)
    if dilate:
        mask = _ndi.binary_dilation(
            mask, structure=np.ones((3, 3)))
        mask &= mh >= CANOPY_MIN_H
    return mask


def bank_mask_faces(grid):
    """陡岸密植面生成（v6.52 临摹）：坡度 ≥0.35（3 m 格）
    且有冠层的连通域 → 408 面（图面坐标）。成图里台地/
    停车场边缘的成线密植带常既无 OSM 林地多边形、冠层
    又窄到形不成林冠面，带是制图员按地形直接画的——本
    函数按同一证据（岸坡＋冠层掩膜）生成面。调用方负责
    与已有植被面/铺装面求差（只补空白）并裁帧。

    【修复流 D6，2026-11-30】岸带 408 退出生产硬判、保留
    候选（GPT 第二十三/二十四轮审阅裁定）：0.22 门与膨胀
    均按成图带宽对读定值，属成图来源阈值。本函数默认不
    生成任何面（ORIMAP_BANK408=1 仅供对照渲染复现旧口
    径）；候选面与证据统计走 bank_candidate_faces()。"""
    if os.environ.get("ORIMAP_BANK408", "0") == "0":
        return []
    # 阈值口径（QE 实测标定）：成图岸带是整面岸坡（坡面
    # ≥约 0.2 的植被面），不是最陡的坎芯——0.35 只剩窄
    # 线、带读不出来；0.22＋1 格膨胀补孔后与成图带宽
    # 相当。定级仍为 408（成图岸带采样 #8EF76C≈408 色）。
    # 【修复流 D6】此对读定值即退出生产的原因，见函数头。
    return _bank_faces_from_mask(grid, _bank_mask(grid, 0.22,
                                                  True))


def _bank_faces_from_mask(grid, mask):
    """岸带掩膜 → 带状门过滤后的 408 候选面（图面坐标）。"""
    from scipy import ndimage as _ndi
    from shapely.geometry import box as _box
    from shapely.ops import unary_union as _uu
    if mask is None or not mask.any():
        return []
    lab, cnt = _ndi.label(mask, structure=np.ones((3, 3)))
    d, st = grid.d_half, grid.d_step
    out = []
    for ci in range(1, cnt + 1):
        cells = np.argwhere(lab == ci)
        if len(cells) * st * st < 150.0:
            continue
        boxes = []
        for i3, j3 in cells:
            e_c = -d + (j3 + 0.5) * st
            n_c = d - (i3 + 0.5) * st
            boxes.append(_box(e_c - st / 2, n_c - st / 2,
                              e_c + st / 2, n_c + st / 2))
        try:
            u = _uu(boxes)
        except Exception:
            continue
        for part in LowBandGrid._polygonal_parts(u):
            if part.area < 150.0:
                continue
            rect = part.minimum_rotated_rectangle
            try:
                rc = list(rect.exterior.coords)
                sides = sorted([
                    math.hypot(rc[1][0] - rc[0][0],
                               rc[1][1] - rc[0][1]),
                    math.hypot(rc[2][0] - rc[1][0],
                               rc[2][1] - rc[1][1])])
                if sides[1] < 25.0:      # 短小团块不作岸带
                    continue
                # 岸带须是「带」：平均宽度（面积/长边）
                # ≤22 m。r20 复查实证：无此约束时整面
                # 陡坡（餐厅东坡，坡面＋冠层全达标）被
                # 生成成 408 席子（绿 28% vs 成图 6%）
                # ——岸是线状地形，不是坡面本体。
                if part.area / sides[1] > 22.0:
                    continue
            except Exception:
                continue
            sm = _smooth_poly(part)
            for q in LowBandGrid._polygonal_parts(sm):
                if q.area >= 150.0:
                    out.append(grid.poly_to_xy(q))
    return out


def bank_candidate_faces(grid, slope_min=0.22):
    """修复流 D6 候选登记：无膨胀掩膜（slope≥slope_min ∧
    冠层）连通域 → 带状门（同生产旧口径：≥150 m²、长边
    ≥25 m、平均宽 ≤22 m）过滤，逐面返回 stage 帧多边形
    与 LAS 证据统计（坡度均值、冠层格占比、低带占用
    band/tot 均值、格数）。只登记、不落图；证据判读与
    去向由调用方（修复流脚本）按 GPT 裁定执行。"""
    from scipy import ndimage as _ndi
    from shapely.geometry import box as _box
    from shapely.ops import unary_union as _uu
    mask = _bank_mask(grid, slope_min, False)
    if mask is None or not mask.any():
        return []
    slope = _slope3_grid(grid)
    mh = grid.maxh3
    band = getattr(grid, "band", None)
    tot = getattr(grid, "tot", None)
    lab, cnt = _ndi.label(mask, structure=np.ones((3, 3)))
    d, st = grid.d_half, grid.d_step
    out = []
    for ci in range(1, cnt + 1):
        cells = np.argwhere(lab == ci)
        if len(cells) * st * st < 150.0:
            continue
        ii = cells[:, 0]
        jj = cells[:, 1]
        stats = {
            "cells": int(len(cells)),
            "slope_mean": float(np.nanmean(slope[ii, jj])),
            "canopy_frac": float(np.mean(
                mh[ii, jj] >= CANOPY_MIN_H)),
        }
        if band is not None and tot is not None:
            _t = tot[ii, jj].astype(float)
            _b = band[ii, jj].astype(float)
            _ok = _t > 0
            stats["low_share"] = (
                float(np.sum(_b[_ok]) / np.sum(_t[_ok]))
                if _ok.any() and np.sum(_t[_ok]) > 0 else None)
            stats["pulses"] = int(np.sum(_t))
            _mid = getattr(grid, "mid", None)
            if _mid is not None and stats["low_share"] is not None:
                _m = _mid[ii, jj].astype(float)
                stats["mid_share"] = float(
                    np.sum(_m[_ok]) / np.sum(_t[_ok]))
                stats["obstacle_share"] = float(
                    stats["low_share"] + stats["mid_share"])
        boxes = []
        for i3, j3 in cells:
            e_c = -d + (j3 + 0.5) * st
            n_c = d - (i3 + 0.5) * st
            boxes.append(_box(e_c - st / 2, n_c - st / 2,
                              e_c + st / 2, n_c + st / 2))
        try:
            u = _uu(boxes)
        except Exception:
            continue
        for part in LowBandGrid._polygonal_parts(u):
            if part.area < 150.0:
                continue
            rect = part.minimum_rotated_rectangle
            try:
                rc = list(rect.exterior.coords)
                sides = sorted([
                    math.hypot(rc[1][0] - rc[0][0],
                               rc[1][1] - rc[0][1]),
                    math.hypot(rc[2][0] - rc[1][0],
                               rc[2][1] - rc[1][1])])
                if sides[1] < 25.0:
                    continue
                if part.area / sides[1] > 22.0:
                    continue
            except Exception:
                continue
            stats["width_mean"] = float(part.area / sides[1])
            stats["length_m"] = float(sides[1])
            sm = _smooth_poly(part)
            for q in LowBandGrid._polygonal_parts(sm):
                if q.area >= 150.0:
                    out.append((q, dict(stats)))
    return out


def cliff_foot_faces(grid):
    """崖下带面生成（2026-11-19 Lijian 定案）：断崖/陡岸
    下方的崖下带，植物虽不高，但属悬崖之下陡破碎地面、
    不可能穿行，成图按深绿（≥408）表达——地形位置本身
    即不可穿行证据，与植被高度、冠层无关。故本函数只
    用坡度证据：坡度 ≥0.35（3 m 格）的连通带、带状门
    （长边 ≥25 m、平均宽 ≤22 m，与岸带同门）→ 408 面
    （图面坐标）。调用方负责与已有面求差（只补空白）。"""
    from scipy import ndimage as _ndi
    from shapely.geometry import box as _box
    from shapely.ops import unary_union as _uu
    slope = _slope3_grid(grid)
    if slope is None:
        return []
    mask = slope >= 0.35
    if not mask.any():
        return []
    mask = _ndi.binary_dilation(mask,
                                structure=np.ones((3, 3)))
    mask &= slope >= 0.30
    lab, cnt = _ndi.label(mask, structure=np.ones((3, 3)))
    d, st = grid.d_half, grid.d_step
    out = []
    for ci in range(1, cnt + 1):
        cells = np.argwhere(lab == ci)
        if len(cells) * st * st < 150.0:
            continue
        boxes = []
        for i3, j3 in cells:
            e_c = -d + (j3 + 0.5) * st
            n_c = d - (i3 + 0.5) * st
            boxes.append(_box(e_c - st / 2, n_c - st / 2,
                              e_c + st / 2, n_c + st / 2))
        try:
            u = _uu(boxes)
        except Exception:
            continue
        for part in LowBandGrid._polygonal_parts(u):
            if part.area < 150.0:
                continue
            rect = part.minimum_rotated_rectangle
            try:
                rc = list(rect.exterior.coords)
                sides = sorted([
                    math.hypot(rc[1][0] - rc[0][0],
                               rc[1][1] - rc[0][1]),
                    math.hypot(rc[2][0] - rc[1][0],
                               rc[2][1] - rc[1][1])])
                if sides[1] < 25.0:
                    continue
                if part.area / sides[1] > 22.0:
                    continue
            except Exception:
                continue
            sm = _smooth_poly(part)
            for q in LowBandGrid._polygonal_parts(sm):
                if q.area >= 150.0:
                    out.append(grid.poly_to_xy(q))
    return out


# ---- 崖下带下限·DTM 坡折通道（r102）----
# 诊断（r102，QE 南带实测）：现有崖下 machinery 在停车场
# 南带西段（x=−40，y −226..−248，成图深绿）三重断点——
# ① 几何作用域：cliff_foot_faces 的掩膜是坡折本体
#   （slope≥0.35 芯），坡脚带在坡折下缘之外：西段坡折芯
#   在 y −216..−198（坡度峰 0.67、高差 7.2 m），白段位于
#   其下脚 10–32 m 的缓坡裙（slope 0.10–0.20、高程续降
#   2.3 m、slope<0.08 的平地在 −250 以南才出现）——掩膜
#   到不了坡脚；东段（x=40）坡折芯在 −246..−234，白段
#   正压在坡折本体上，故东成带、西独漏。
# ② 生成通道只补空白：白段已被现有 forest 面（1,006 m²，
#   y −264..−219）覆盖，生成面被求差消灭。
# ③ 唯一升档通道 apply_bank_rule 要求冠层占比 ≥0.90，
#   白段实测 0.62 被否——而崖下带则（2026-11-19 定案）
#   明言位置证据独立于植被，冠层门与则相悖。
# 本通道：坡折由 DTM 本身成立（不依赖已生成陡岸符号），
# 坡脚带＝坡折芯向低处沿缓坡裙生长的连通域；对域内现有
# 植被面设 ≥408 下限（只升不降、实勘面不动），与符号型
# 崖下生成通道取并集（生成补空白、本通道抬已有面）。
CF_CORE_SLOPE = 0.30      # 坡折芯：与 cliff 生成口径（0.35 芯
                          # 膨胀至 0.30）的外缘一致；西/东段
                          # 实测芯界 −216/−246 均在此口径下
CF_CORE_MIN_CELLS = 9     # 芯连通域最小格数（81 m²），滤孤点
CF_CORE_MIN_DROP = 5.0    # 芯连通域最小高程差（m）：真崖壁/
                          # 台地边实测 8–28 m；山腹普通陡段连
                          # 通域多 ≤4 m（r102 首版 1.0 门下
                          # 108 面被抬、整片山腹成域——过宽）
CF_CORE_MAX_WIDTH = 22.0  # 芯须是「带」：均宽（面积/长边）
                          # ≤22 m，与岸带/崖下生成同门；停
                          # 车场南崖实测 16.2 m；山顶北坡陡
                          # 面系统 35.3 m 是坡面本体、不入
CF_CORE_UPHILL_MAX = 0.16  # 芯上缘须有被挡的平顶：上坡侧
                          # 12 m 环带（高程 ≥ 芯 P90−0.5 的
                          # 格）平均坡度 ≤0.16——停车场台
                          # 地实测 0.145；山腹陡段上坡仍陡
                          # （0.18–0.23）被此门滤除
CF_APRON_SLOPE_MIN = 0.08  # 坡脚裙下限：西段裙面实测 0.096–
                          # 0.204，−250 以南降至 0.065–0.081
                          # 且冠层消失（平地）——0.08 落带尾
CF_APRON_MAX_CELLS = 13   # 生长距芯上限 ≈39 m（西段需 34 m）


def cliff_foot_floor_faces(grid):
    """DTM 坡折坡脚带多边形（图面坐标）：坡折芯（slope
    ≥0.30 的实质连通域）＋向低处沿 ≥0.08 缓坡裙生长的坡
    脚带。此为「下限域」——调用方对域内已有植被面设
    ≥408 下限；空白处仍由 cliff_foot_faces 生成通道负责。
    结果缓存于 grid 对象。"""
    got = getattr(grid, "_cf_floor_faces", None)
    if got is not None:
        return got
    from scipy import ndimage as _ndi
    from shapely.geometry import box as _box
    from shapely.ops import unary_union as _uu
    slope = _slope3_grid(grid)
    grid._cf_floor_faces = []
    if slope is None or grid.dtm3 is None:
        return []
    dtm = np.where(grid.dtm3 > -900, grid.dtm3, np.nan)
    valid = np.isfinite(dtm) & np.isfinite(slope)
    d, st = grid.d_half, grid.d_step
    core = (slope >= CF_CORE_SLOPE) & valid
    if not core.any():
        return []
    lab, cnt = _ndi.label(core, structure=np.ones((3, 3)))
    keep = np.zeros_like(core)
    narrow_mask = np.zeros_like(core)   # 分段宽门切出的
    # 窄墙段格（r110 rim 复合体身份判据的出身标记）
    for ci in range(1, cnt + 1):
        cells = lab == ci
        nc = int(cells.sum())
        if nc < CF_CORE_MIN_CELLS:
            continue
        ev = dtm[cells]
        ev = ev[np.isfinite(ev)]
        if ev.size == 0 or ev.max() - ev.min() \
                < CF_CORE_MIN_DROP:
            continue
        # 带宽门：芯连通域协方差主轴长边，均宽＝面积/长边
        ii, jj = np.where(cells)
        _es = -d + (jj + 0.5) * st
        _ns = d - (ii + 0.5) * st
        _pts = np.column_stack([_es, _ns])
        _cen = _pts - _pts.mean(0)
        try:
            _cov = np.cov(_cen.T)
            _wv, _vv = np.linalg.eigh(_cov)
            _pr = _cen @ _vv[:, ::-1]
            _ext = _pr.max(0) - _pr.min(0)
            _long = max(float(_ext[0]), 1.0)
        except Exception:
            continue

        def _uphill_ok(_seg):
            # 平顶门：上坡侧 12 m 环带（高程 ≥ 段 P90
            # −0.5）平均坡度——被挡平顶实测 0.145，
            # 山腹续陡 0.18+
            _ev = dtm[_seg]
            _ev = _ev[np.isfinite(_ev)]
            if _ev.size == 0:
                return False
            _dil = _ndi.binary_dilation(
                _seg, iterations=4)
            _ring = _dil & ~_seg & valid
            _p90 = np.percentile(_ev, 90)
            _up = _ring & (dtm >= _p90 - 0.5)
            if int(_up.sum()) >= 5:
                if float(np.mean(slope[_up])) \
                        > CF_CORE_UPHILL_MAX:
                    return False
            return True

        if nc * st * st / _long > CF_CORE_MAX_WIDTH:
            # 分段宽度门（r109，采石场实证）：连通域把
            # 独立崖壁与整面陡坡链成一域时，整域均宽
            # 一票否决会把真崖段连带杀掉——QE 采石场
            # 西壁（局部宽 10–15 m、高差 7 m）与山顶
            # 北坡陡面系统（均宽 35.3 m）同属一芯
            # （13,527 m²），整域门下采石场崖下带整段
            # 缺失。改按局部宽度分段：形态学开运算
            # （半径 ≈11 m 盘）留下的部分＝局部宽
            # ≥~22 m 的坡面本体（仍排除，与 r102
            # 「坡面本体不入」原意一致）；开运算吃掉
            # 的窄部逐段过格数/高差/平顶三门后入芯。
            _dk = np.zeros((9, 9), dtype=bool)
            for _a in range(9):
                for _b in range(9):
                    if (_a - 4) ** 2 + (_b - 4) ** 2 <= 16:
                        _dk[_a, _b] = True
            try:
                _opened = _ndi.binary_opening(
                    cells, structure=_dk)
            except Exception:
                continue
            _narrow = cells & ~_opened
            if not _narrow.any():
                continue
            _lab2, _cnt2 = _ndi.label(
                _narrow, structure=np.ones((3, 3)))
            for _si in range(1, _cnt2 + 1):
                _seg = _lab2 == _si
                _ns_c = int(_seg.sum())
                if _ns_c < CF_CORE_MIN_CELLS:
                    continue
                _sev = dtm[_seg]
                _sev = _sev[np.isfinite(_sev)]
                if _sev.size == 0 or _sev.max() \
                        - _sev.min() < CF_CORE_MIN_DROP:
                    continue
                if not _uphill_ok(_seg):
                    continue
                keep |= _seg
                narrow_mask |= _seg
                grid._cf_seg_diag = getattr(
                    grid, "_cf_seg_diag", [])
                grid._cf_seg_diag.append(
                    ("narrow-seg", _ns_c * st * st,
                     float(_sev.max() - _sev.min())))
            continue
        if not _uphill_ok(cells):
            continue
        keep |= cells
    if not keep.any():
        return []
    # 密灌芯段（r109）：keep 芯逐连通段算 S27（band_c3
    # >0.28 的 27 格窗占比，1 m 格采样）——崖下位置＋
    # 密灌双证据同在的芯段（如采石场 rim），其坡脚域
    # 在 apply 侧合成 410 下限；整域均值会被合并大域
    # 稀释，故按芯段本体判定、apply 侧以芯段 15 m 缓
    # 冲∩下限域定位。
    grid._cf_core_dense = []
    grid._cf_complex = []
    try:
        if grid.band_c3 is not None:
            _sh1 = _ndi.uniform_filter(
                (np.asarray(grid.band_c3, dtype=float)
                 > 0.28).astype(float), size=27,
                mode="nearest")
            _gh1 = grid.g_half
            _klab, _kcnt = _ndi.label(
                keep, structure=np.ones((3, 3)))
            for _ki in range(1, _kcnt + 1):
                _kcells = np.argwhere(_klab == _ki)
                if len(_kcells) < CF_CORE_MIN_CELLS:
                    continue
                _vals = []
                for _i3, _j3 in _kcells:
                    _ex = -d + (_j3 + 0.5) * st
                    _ny = d - (_i3 + 0.5) * st
                    _j1 = int(_ex + _gh1)
                    _i1 = int(_gh1 - _ny)
                    if 0 <= _i1 < _sh1.shape[0] \
                            and 0 <= _j1 < _sh1.shape[1]:
                        _vals.append(_sh1[_i1, _j1])
                if not _vals or float(np.mean(_vals)) \
                        < 0.20:
                    continue
                _kboxes = []
                for _i3, _j3 in _kcells:
                    _ec = -d + (_j3 + 0.5) * st
                    _nc = d - (_i3 + 0.5) * st
                    _kboxes.append(_box(
                        _ec - st / 2, _nc - st / 2,
                        _ec + st / 2, _nc + st / 2))
                try:
                    _ku = _uu(_kboxes)
                except Exception:
                    continue
                for _kp in LowBandGrid._polygonal_parts(
                        _ku):
                    if _kp.area >= 81.0:
                        grid._cf_core_dense.append(
                            grid.poly_to_xy(_kp))
                # rim 复合体（r110）：墙段出身（分段
                # 宽门自宽分量切出的窄墙段，narrow_
                # mask 占本分量 ≥50%）且密灌的芯段，
                # 是离散地貌单元（崖壁/采石场 rim）：
                # 其自带裙（自本段按原生长规则生长
                # 的坡脚裙）与芯同属一个复合体，
                # apply 侧 410 域以复合体为准。普通
                # 坡链芯（整分量窄带）不入——其裙是
                # 坡面续延、非单元边界，410 域仍以
                # 芯＋15 m 为限（QE 实证：采石场段
                # 复合体盖 fin 块 0.91、buf15 仅
                # 0.71；坡链段整裙入 410 域会把坡
                # 面 405 误升）。
                try:
                    _kmask = _klab == _ki
                    _nshare = float(
                        narrow_mask[_kmask].sum()) \
                        / float(_kmask.sum())
                    if _nshare >= 0.5:
                        from collections import deque \
                            as _dq_c
                        _dist = np.where(
                            _kmask, 0, -1).astype(
                                np.int32)
                        _qq = _dq_c(map(
                            tuple, np.argwhere(_kmask)))
                        _HH, _WW = slope.shape
                        while _qq:
                            _i, _j = _qq.popleft()
                            _dc = _dist[_i, _j]
                            if _dc >= CF_APRON_MAX_CELLS:
                                continue
                            for _di in (-1, 0, 1):
                                for _dj in (-1, 0, 1):
                                    if _di == 0 \
                                            and _dj == 0:
                                        continue
                                    _ii = _i + _di
                                    _jj = _j + _dj
                                    if not (0 <= _ii < _HH
                                            and 0 <= _jj
                                            < _WW):
                                        continue
                                    if _dist[_ii, _jj] >= 0 \
                                            or not valid[
                                                _ii, _jj]:
                                        continue
                                    _s = slope[_ii, _jj]
                                    if _s < \
                                            CF_APRON_SLOPE_MIN \
                                            or _s >= \
                                            CF_CORE_SLOPE:
                                        continue
                                    if dtm[_ii, _jj] \
                                            > dtm[_i, _j] \
                                            + 0.3:
                                        continue
                                    _dist[_ii, _jj] = \
                                        _dc + 1
                                    _qq.append((_ii, _jj))
                        _rboxes = []
                        for _i3, _j3 in np.argwhere(
                                _dist >= 0):
                            _ec = -d + (_j3 + 0.5) * st
                            _nc = d - (_i3 + 0.5) * st
                            _rboxes.append(_box(
                                _ec - st / 2,
                                _nc - st / 2,
                                _ec + st / 2,
                                _nc + st / 2))
                        if _rboxes:
                            _ru = _uu(_rboxes)
                            for _rp in \
                                    LowBandGrid \
                                    ._polygonal_parts(_ru):
                                if _rp.area >= 100.0:
                                    grid._cf_complex \
                                        .append(
                                            grid.poly_to_xy(
                                                _rp))
                except Exception:
                    pass
    except Exception:
        grid._cf_core_dense = []
    # 向低处生长：8 邻域 BFS，每步高程 ≤ 前沿格高程＋0.3 m
    # （格噪声容差），坡度须仍在裙面区间 [0.08, 0.30)。
    from collections import deque
    dist = np.where(keep, 0, -1).astype(np.int32)
    dq = deque(map(tuple, np.argwhere(keep)))
    H, W = slope.shape
    while dq:
        i, j = dq.popleft()
        dc = dist[i, j]
        if dc >= CF_APRON_MAX_CELLS:
            continue
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                if di == 0 and dj == 0:
                    continue
                ii, jj = i + di, j + dj
                if not (0 <= ii < H and 0 <= jj < W):
                    continue
                if dist[ii, jj] >= 0 or not valid[ii, jj]:
                    continue
                s = slope[ii, jj]
                if s < CF_APRON_SLOPE_MIN or s >= CF_CORE_SLOPE:
                    continue
                if dtm[ii, jj] > dtm[i, j] + 0.3:
                    continue
                dist[ii, jj] = dc + 1
                dq.append((ii, jj))
    foot = dist >= 0
    lab2, cnt2 = _ndi.label(foot, structure=np.ones((3, 3)))
    d, st = grid.d_half, grid.d_step
    out = []
    for ci in range(1, cnt2 + 1):
        cells = np.argwhere(lab2 == ci)
        if len(cells) * st * st < 100.0:
            continue
        boxes = []
        for i3, j3 in cells:
            e_c = -d + (j3 + 0.5) * st
            n_c = d - (i3 + 0.5) * st
            boxes.append(_box(e_c - st / 2, n_c - st / 2,
                              e_c + st / 2, n_c + st / 2))
        try:
            u = _uu(boxes)
        except Exception:
            continue
        for part in LowBandGrid._polygonal_parts(u):
            if part.area < 100.0:
                continue
            sm = _smooth_poly(part)
            for q in LowBandGrid._polygonal_parts(sm):
                if q.area >= 100.0:
                    out.append(grid.poly_to_xy(q))
    grid._cf_floor_faces = out
    grid._cf_floor_faces = out
    return out


def apply_cliff_foot_floor(records, floor_polys,
                           protect=None, dense_polys=None,
                           complex_polys=None):
    """崖下带下限（r102）：与坡脚带域相交 ≥60 m² 的现有
    植被面（≤406、非实勘定级）——相交占面 ≥85% 者整面
    升 408，否则切分：带内部分另立 408 记录、带外余部
    保留原 kind。就地改 records 并返回 (新增记录, 统计)。
    只升不降；下限与既有判级取合成（max），不重复计。
    protect：保护多边形列表（实勘裁决盘＋探针点缓冲）——
    与之相交的面整面跳过：位置推断（L2/L3）不得改动 L4
    裁决面与校准面（r102 首版无此护栏，切碎 q7 的 406
    校准面，探针破防——教训入册）。
    灌木合成（r109）：dense_polys 给出密灌芯段
    （cliff_foot_floor_faces 按芯段 S27≥0.20 判定）
    时，先行一遍 410 合成——域＝密灌芯段 15 m 缓冲
    ∩下限域（崖下位置＋密灌双证据，成图采石场 rim
    复合体读 410；目标 410 时 ≤408 的面可升，under
    家族无 410 档自动保持），其余域再行 408 遍
    （≤406）。dense_polys 缺失时行为与 r102 版逐字
    一致。
    rim 复合体（r110）：complex_polys 给出墙段出身
    密灌芯段的自带裙复合体（cliff_foot_floor_faces
    构造）时，410 域并入复合体∩下限域——rim＋内坡
    ＋崖下带是一个地貌单元、整读 410（fin 采石场
    块实证）；复合体由坡脚裙生长规则围成、止于裙
    面坡度下限，不溢出到洼地平底（沉床花园）。"""
    stats = {"converted": 0, "split": 0, "area": 0.0,
             "hits": []}
    if not floor_polys:
        return [], stats
    from shapely.ops import unary_union as _uu
    try:
        dom = _uu(floor_polys)
    except Exception:
        return [], stats
    prot = None
    if protect:
        try:
            prot = _uu(protect)
        except Exception:
            prot = None

    def _apply(_records, _dom, _target, _max_cur, _note):
        _added = []
        _st = {"converted": 0, "split": 0, "area": 0.0,
               "hits": []}
        for r in _records:
            cur = _RUNG.get(r.get("kind"))
            if cur is None or cur > _max_cur:
                continue
            if r.get("field_override"):
                continue
            # 文献门封顶 408 标记面不得被后续工序升
            # 410（2026-12-23 双链守卫）。密灌合成
            # 本身有 S27 c3 密灌＋崖脚双证据，对未
            # 标记面保留；带 lit_capped_410 标记者
            # 说明其 410 速度档已被文献门否决自动
            # 定级，升档须实勘正面证据、不走合成。
            if _target == 410 and r.get("lit_capped_410"):
                _st["lit_capped_410_skipped"] = \
                    _st.get("lit_capped_410_skipped", 0) + 1
                continue
            poly = r.get("poly")
            if poly is None or poly.is_empty:
                continue
            _old = r["kind"]
            if prot is not None:
                try:
                    if poly.intersection(prot).area > 1.0:
                        continue
                except Exception:
                    pass
            try:
                inter = poly.intersection(_dom)
            except Exception:
                continue
            if inter is None or inter.area < 60.0:
                continue
            if inter.area >= 0.85 * poly.area:
                r["kind"] = _kind_for(r["kind"], _target)
                r["evidence"] = (r.get("evidence") or "") \
                    + _note
                _st["converted"] += 1
                _st["area"] += poly.area
                _c = poly.centroid
                _st["hits"].append((_c.x, _c.y, _old,
                                    poly.area, poly.area))
                continue
            try:
                rest = poly.difference(_dom)
            except Exception:
                continue
            in_parts = [q for q in
                        LowBandGrid._polygonal_parts(inter)
                        if q.area >= 60.0]
            rest_parts = [q for q in
                          LowBandGrid._polygonal_parts(rest)
                          if q.area >= 25.0]
            if not in_parts:
                continue
            if not rest_parts:
                r["kind"] = _kind_for(r["kind"], _target)
                r["evidence"] = (r.get("evidence") or "") \
                    + _note
                _st["converted"] += 1
                _st["area"] += poly.area
                _c = poly.centroid
                _st["hits"].append((_c.x, _c.y, _old,
                                    poly.area, poly.area))
                continue
            r["poly"] = _uu(rest_parts)
            _fa = 0.0
            for q in in_parts:
                nr = dict(r)
                nr["kind"] = _kind_for(r["kind"], _target)
                nr["poly"] = q
                nr["evidence"] = (r.get("evidence") \
                                  or "") + _note
                _added.append(nr)
                _fa += q.area
            _st["split"] += 1
            _st["area"] += _fa
            _c = poly.centroid
            _st["hits"].append((_c.x, _c.y, _old,
                                poly.area, _fa))
        return _added, _st

    _pool = list(records)
    if dense_polys:
        try:
            _dom_d = _uu([p.buffer(15.0)
                          for p in dense_polys])
            _dom_d = _dom_d.intersection(dom)
            if complex_polys:
                _cx = _uu(complex_polys).intersection(
                    dom)
                if _cx is not None \
                        and not _cx.is_empty:
                    _dom_d = _uu([_dom_d, _cx])
                    stats["complex"] = round(
                        float(_cx.area), 1)
        except Exception:
            _dom_d = None
        if _dom_d is not None and not _dom_d.is_empty:
                _a1, _s1 = _apply(
                    _pool, _dom_d, 410, 408,
                    "；崖下带下限＋密灌合成（DTM 坡折坡"
                    "脚＋S27 密灌，r109）")
                _pool = _pool + _a1
                for _k in ("converted", "split", "area"):
                    stats[_k] += _s1[_k]
                stats["hits"] += _s1["hits"]
                stats["dense410"] = _s1["converted"] \
                    + _s1["split"]
                stats["lit_capped_410_skipped"] = \
                    _s1.get("lit_capped_410_skipped", 0)
    _a2, _s2 = _apply(
        _pool, dom, 408, 406,
        "；崖下带下限（DTM 坡折坡脚位置判 ≥408，r102）")
    for _k in ("converted", "split", "area"):
        stats[_k] += _s2[_k]
    stats["hits"] += _s2["hits"]
    # 新增记录 = 两遍 added 中不属于原 records 的对象
    _orig_ids = {id(r) for r in records}
    added = [r for r in _pool if id(r) not in _orig_ids]
    return added, stats


def apply_cliff_foot_floor_all(records, areas, org_meta,
                               grid, protect=None):
    """崖下带下限全应用（r102）：canopy 记录＋areas 植被
    面两路。就地改 records、返回 (areas, 合并统计)。已
    ≥408 的面被下限函数自动跳过，故可在多个工序时点重
    复调用（还原/场重判等晚出工序新生的 405 面靠晚时点
    调用兜住）。protect 透传（裁决/探针保护）。"""
    stats = {"converted": 0, "split": 0, "area": 0.0,
             "hits": []}
    faces = cliff_foot_floor_faces(grid)
    if not faces:
        return areas, stats
    _dense = getattr(grid, "_cf_core_dense", None)
    _cplx = getattr(grid, "_cf_complex", None)
    added, st = apply_cliff_foot_floor(records, faces,
                                       protect,
                                       dense_polys=_dense,
                                       complex_polys=_cplx)
    if added:
        records.extend(added)
    veg = ("forest", "veg_slow", "veg_walk", "veg_fight",
           "under_slow", "under_fight")
    # 治理 G1（v6.66 zip 对齐审计）：重建 areas 时 meta
    # 必须随面同行。此前 kept（非植被）＋rec（植被）＋
    # add2（切分新增）重排 areas，却只给 add2 在
    # area_meta 尾部追加——两表长度仍等（strict 入参）
    # 但顺序整体错位，证据配到别的面上且无任何报错，
    # 下游 stamp 还会把错配合法化。现入参先过 prefix
    # 契约校验（meta 过长/换位报错；prefix 尾面 meta
    # 记 None），每面携带自身 meta 穿过重排，add2 新面
    # 配崖下带 meta，重建后两表 strict 同位。areas 的
    # 几何与顺序与旧口径逐字一致，只修 meta 配对。
    _metas = (org_meta.get("area_meta")
              if org_meta is not None else None)
    if _metas is not None:
        _gov.check_pairing(areas, _metas,
                           "apply_cliff_foot_floor_all 入口",
                           contract="prefix")
    def _meta_at(_i):
        return _metas[_i] if _metas is not None \
            and _i < len(_metas) else None
    rec = [{"kind": _k, "poly": _p, "evidence": "",
            "_area_meta": _meta_at(_i)}
           for _i, (_k, _p) in enumerate(areas) if _k in veg]
    # 文献门封顶几何标记（infer_exposed_grades 存
    # grid._lit_capped_410_polys）：areas 面与封顶
    # 几何重叠 >=50% 面面积者打 lit_capped_410，
    # 密灌合成跳过升 410（双链守卫）。无标记几何
    # 时行为逐字不变。
    _capped = getattr(grid, "_lit_capped_410_polys", None)
    if _capped:
        try:
            from shapely.ops import unary_union as _uu_cap
            _cap_u = _uu_cap(list(_capped))
            _marked = 0
            for _r in rec:
                _p = _r["poly"]
                if _p is None or _p.is_empty or \
                        not _p.intersects(_cap_u):
                    continue
                if _p.intersection(_cap_u).area \
                        >= 0.5 * _p.area:
                    _r["lit_capped_410"] = True
                    _marked += 1
            stats["lit_capped_410_faces_marked"] = _marked
        except Exception as _cap_e:
            stats["lit_capped_410_mark_error"] = repr(_cap_e)
    add2, st2 = apply_cliff_foot_floor(rec, faces, protect,
                                       dense_polys=_dense,
                                       complex_polys=_cplx)
    stats["lit_capped_410_skipped"] = (
        st.get("lit_capped_410_skipped", 0)
        + st2.get("lit_capped_410_skipped", 0))
    if st2["converted"] or st2["split"]:
        kept = [((_k, _p), _meta_at(_i))
                for _i, (_k, _p) in enumerate(areas)
                if _k not in veg]
        _pairs = kept + [((_r["kind"], _r["poly"]),
                          _r.get("_area_meta")) for _r in rec] + \
            [((_r["kind"], _r["poly"]), {
                "evidence": "崖下带下限切分（DTM 坡折"
                            "坡脚，r102）",
                "confidence": "high",
                "key": "cliff_foot_floor"}) for _r in add2]
        areas = [_f for _f, _m in _pairs]
        if org_meta is not None:
            if _metas is None:
                print("  治理 G1：apply_cliff_foot_floor_all "
                      "入参 org_meta 无 area_meta——按重建后"
                      "面序新建（旧面 None 占位、切分面带"
                      "崖下带证据），不静默缺席")
            org_meta["area_meta"] = [_m for _f, _m in _pairs]
    for _k in ("converted", "split", "area"):
        stats[_k] += st[_k] + st2[_k]
    stats["hits"] = st["hits"] + st2["hits"]
    return areas, stats


def apply_bank_rule(records, grid):
    """坡面密植面（现行 ≤406）至少落 408。就地改 kind，
    返回统计。仅地形证据升档，不降档；实勘/先验定级面
    （field_override）不动。"""
    stats = {"checked": 0, "upgraded": 0}
    if grid is None or grid.dtm3 is None or grid.maxh3 is None:
        return stats
    dtm = np.where(grid.dtm3 > -900, grid.dtm3, np.nan)
    if not np.isfinite(dtm).any():
        return stats
    fill = float(np.nanmean(dtm))
    gy, gx = np.gradient(np.nan_to_num(dtm, nan=fill),
                         grid.d_step)
    slope = np.hypot(gx, gy)
    mh = grid.maxh3
    d, st = grid.d_half, grid.d_step
    from matplotlib.path import Path as _MplPath
    for r in records:
        cur = _RUNG.get(r.get("kind"))
        if cur is None or cur > 406:
            continue
        if r.get("field_override"):
            continue
        # 注：低带实测开阔不作否决——本则的适用面恰是低带
        # 沉默/近零的坡面密植带（冠层遮蔽＋带窄），坡度门
        # （≥0.15）与冠层门（≥90%）已把平地开阔面排除在
        # 外；五稿实测：带面 lb_share_c3<0.005 曾被旧守卫
        # 误杀，六稿起取消该守卫。
        poly = r.get("poly")
        if poly is None or poly.area < BANK_MIN_AREA:
            continue
        stats["checked"] += 1
        try:
            pe = grid.poly_to_en(poly)
            minx, miny, maxx, maxy = pe.bounds
            j0 = max(0, int((minx + d) / st))
            j1 = min(slope.shape[1], int((maxx + d) / st) + 1)
            i0 = max(0, int((d - maxy) / st))
            i1 = min(slope.shape[0], int((d - miny) / st) + 1)
            if i1 <= i0 or j1 <= j0:
                continue
            es = (np.arange(j0, j1) + 0.5) * st - d
            ns = d - (np.arange(i0, i1) + 0.5) * st
            EE, NN = np.meshgrid(es, ns)
            inside = _MplPath(
                np.asarray(pe.exterior.coords)).contains_points(
                np.column_stack([EE.ravel(), NN.ravel()])
            ).reshape(EE.shape)
            if inside.sum() < 4:
                continue
            sl = slope[i0:i1, j0:j1][inside]
            cf = float((mh[i0:i1, j0:j1][inside]
                        > CANOPY_MIN_H).mean())
            sm = float(np.mean(sl))
        except Exception:
            continue
        if sm >= BANK_SLOPE_MEAN and cf >= BANK_CANOPY_FRAC:
            r["kind"] = _kind_for(r["kind"], 408)
            r["evidence"] = (r.get("evidence") or "") + (
                f"；陡岸密植通则：坡面 slope_mean={sm:.2f}、"
                f"冠层占比 {cf:.0%}，成线密植至少 408")
            stats["upgraded"] += 1
        if os.environ.get("ORIMAP_BANK_DEBUG"):
            _c = poly.centroid
            print(f"    [bank] ({_c.x:+.0f},{_c.y:+.0f}) "
                  f"kind={r.get('kind')} area={poly.area:.0f} "
                  f"slope={sm:.3f} canopy={cf:.2f} "
                  f"up={sm >= BANK_SLOPE_MEAN and cf >= BANK_CANOPY_FRAC}")
    return stats


class LowBandGrid:
    """真北 (e, n) 帧上的低带计数格。1 m 格 row0 = 北（n 最大）。"""

    def __init__(self, lat0, lon0, kx, ky, cos_d, sin_d,
                 band, tot, gnd, band_c3, maxh3, dtm3,
                 g_half, d_half, d_step, has_c3, source_note,
                 mid=None):
        self.lat0, self.lon0 = lat0, lon0
        self.kx, self.ky = kx, ky
        self._cos, self._sin = cos_d, sin_d
        self.band, self.tot, self.gnd = band, tot, gnd
        self.band_c3 = band_c3
        # 中带（2–6 m）计数格（r114-B 派生，T-7 生产化）：
        # 与 band 同格（1 m、keep 且 cls!=2、2<=h<6）；旧 npz
        # 无此数组时为 None，深级证据门据此静默（并在统计
        # 里声明），不许拿低带单带冒充低+中带证据。
        self.mid = mid
        self.has_mid = mid is not None
        self.maxh3, self.dtm3 = maxh3, dtm3
        self.g_half = float(g_half)
        self.d_half, self.d_step = float(d_half), float(d_step)
        self.has_c3 = bool(has_c3)
        self.source_note = source_note

    # ---- 坐标互转：引擎图面 (x, y) ↔ 真北 (e, n) ----
    def to_en(self, x, y):
        return (x * self._cos + y * self._sin,
                -x * self._sin + y * self._cos)

    def to_xy(self, e, n):
        return (e * self._cos - n * self._sin,
                e * self._sin + n * self._cos)

    @staticmethod
    def _polygonal_parts(poly):
        """任意几何 → 多边形部分列表（交集可能产出
        GeometryCollection，含线/点成分，须先剥离）。"""
        from shapely.geometry import (GeometryCollection,
                                      MultiPolygon, Polygon)
        if isinstance(poly, Polygon):
            return [poly] if not poly.is_empty else []
        if isinstance(poly, (MultiPolygon, GeometryCollection)):
            out = []
            for g in poly.geoms:
                out.extend(LowBandGrid._polygonal_parts(g))
            return out
        return []

    def poly_to_en(self, poly):
        from shapely.geometry import MultiPolygon, Polygon
        parts = [Polygon([self.to_en(x, y)
                          for x, y in p.exterior.coords])
                 for p in self._polygonal_parts(poly)]
        if len(parts) == 1:
            return parts[0]
        return MultiPolygon(parts)

    def poly_to_xy(self, poly):
        from shapely.geometry import MultiPolygon, Polygon
        parts = [Polygon([self.to_xy(e, n)
                          for e, n in p.exterior.coords])
                 for p in self._polygonal_parts(poly)]
        if len(parts) == 1:
            return parts[0]
        return MultiPolygon(parts)

    # ---- 栅格窗口（1 m 格，e/n 窗口 → 数组切片）----
    def _win1(self, e0, e1, n0, n1):
        g = self.g_half
        ix0 = max(0, int(math.floor(e0 + g)))
        ix1 = min(self.band.shape[1], int(math.ceil(e1 + g)))
        iy0 = max(0, int(math.floor(g - n1)))
        iy1 = min(self.band.shape[0], int(math.ceil(g - n0)))
        return iy0, iy1, ix0, ix1

    def unit_feats(self, poly_en):
        """林分（真北坐标面）的低带特征汇总（复跑 unit_feats 口径）。

        返回 dict 或 None（面在格外/无有效格）。coverage = 面内
        tot>0 的 1 m 格面积占面面积比。
        """
        from PIL import Image, ImageDraw
        minx, miny, maxx, maxy = poly_en.bounds
        iy0, iy1, ix0, ix1 = self._win1(minx, maxx, miny, maxy)
        if iy1 <= iy0 or ix1 <= ix0:
            return None
        w, h = ix1 - ix0, iy1 - iy0
        img = Image.new("1", (w, h), 0)
        dr = ImageDraw.Draw(img)
        g = self.g_half

        def px(e, n):
            return (e + g - ix0, (g - n) - iy0)

        from shapely.geometry import Polygon, MultiPolygon
        parts = (list(poly_en.geoms) if isinstance(poly_en, MultiPolygon)
                 else [poly_en])
        for p in parts:
            if isinstance(p, Polygon) and not p.is_empty:
                dr.polygon([px(e, n) for e, n in p.exterior.coords],
                           fill=1)
        mask = np.asarray(img, dtype=bool)
        if not mask.any():
            return None
        band = self.band[iy0:iy1, ix0:ix1][mask]
        tot = self.tot[iy0:iy1, ix0:ix1][mask]
        gnd = self.gnd[iy0:iy1, ix0:ix1][mask]
        ncells = float(mask.sum())
        nb, nt, ng = float(band.sum()), float(tot.sum()), float(gnd.sum())
        # v6.66 item14 证据覆盖语义：coverage 分母含格外面
        # 积——面大半在格外时旧口径只数格内掩膜格、覆盖率
        # 虚高（部分覆盖冒充全覆盖，BCCH 形态）。格内面
        # out_area=0、口径逐字不变（QE 不受影响）；格外
        # 部分按未覆盖计，证据缺席≠证据为负。
        try:
            from shapely.geometry import box as _box_cov
            _in_area = poly_en.intersection(
                _box_cov(-g, -g, g, g)).area
            _out_area = max(0.0, poly_en.area - _in_area)
        except Exception:
            _out_area = 0.0
        cov = float((tot > 0).sum()) / (ncells + _out_area) \
            if ncells else 0.0
        _hb_raw = nb / nt if nt > 0 else float("nan")
        feats = {
            "lb_dens": nb / ncells,
            "lb_occ1": float((band > 0).mean()),
            # no class 3: lb_share is c3-equivalent (converted),
            # raw height-band share disclosed separately
            "lb_share": (_hb_raw if (self.has_c3 and self.band_c3 is not None)
                         else hb_share_to_c3eq(_hb_raw)),
            "lb_share_hb_raw": _hb_raw,
            "gnd_dens": ng / ncells,
            "tot_dens": nt / ncells,
            "coverage": cov,
            "cells": int(ncells),
        }
        if self.has_c3 and self.band_c3 is not None:
            bc3 = self.band_c3[iy0:iy1, ix0:ix1][mask]
            feats["lb_share_c3"] = (float(bc3.sum()) / nt
                                    if nt > 0 else float("nan"))
            feats["lb_dens_c3"] = float(bc3.sum()) / ncells
        return feats

    def face_band_stats(self, poly_en):
        """面内逐带计数汇总（r114-B 深级证据门用）：与
        unit_feats 同栅格化口径，返回 {band, mid, tot,
        gnd, cells} 原始计数（mid 无数据时为 None）；
        面在格外/无有效格返回 None。"""
        from PIL import Image, ImageDraw
        if poly_en is None or poly_en.is_empty:
            return None
        minx, miny, maxx, maxy = poly_en.bounds
        iy0, iy1, ix0, ix1 = self._win1(minx, maxx, miny, maxy)
        if iy1 <= iy0 or ix1 <= ix0:
            return None
        w, h = ix1 - ix0, iy1 - iy0
        img = Image.new("1", (w, h), 0)
        dr = ImageDraw.Draw(img)
        g = self.g_half

        def px(e, n):
            return (e + g - ix0, (g - n) - iy0)

        from shapely.geometry import Polygon, MultiPolygon
        parts = (list(poly_en.geoms)
                 if isinstance(poly_en, MultiPolygon)
                 else [poly_en])
        for p in parts:
            if isinstance(p, Polygon) and not p.is_empty:
                dr.polygon([px(e, n)
                            for e, n in p.exterior.coords],
                           fill=1)
        mask = np.asarray(img, dtype=bool)
        if not mask.any():
            return None
        out = {"cells": int(mask.sum())}
        for name, arr in (("band", self.band), ("tot", self.tot),
                          ("gnd", self.gnd), ("mid", self.mid)):
            if arr is None:
                out[name] = None
            else:
                out[name] = float(arr[iy0:iy1, ix0:ix1][mask].sum())
        return out

    def _agg_grid(self, k):
        """1 m 计数格按 k×k 聚合：返回 (share, tot, has_c3)。
        口径与特征协议一致（c3 优先、高度带代行）。"""
        g = self.g_half
        n1m = self.band.shape[0]
        nb = (n1m // k) * k
        tot = self.tot[:nb, :nb].reshape(nb // k, k, nb // k, k)
        tot = tot.sum(axis=(1, 3))
        if self.has_c3 and self.band_c3 is not None:
            src = self.band_c3
            share_src = src[:nb, :nb].reshape(
                nb // k, k, nb // k, k).sum(axis=(1, 3))
            has = True
        else:
            share_src = self.band[:nb, :nb].reshape(
                nb // k, k, nb // k, k).sum(axis=(1, 3))
            has = False
        with np.errstate(invalid="ignore", divide="ignore"):
            share = np.where(tot > 0, share_src / np.maximum(tot, 1),
                             np.nan)
        if not has:
            share = hb_share_to_c3eq(share)
        return share, tot, has

    def share_grid9(self):
        """9 m 格的候选检出份额面（c3 口径优先）：返回
        (share 数组, has_c3, 格边长, 原点 e0/n1)。"""
        share, _tot, has = self._agg_grid(int(CAND_CELL))
        return share, has, int(CAND_CELL), (-self.g_half, self.g_half)

    def block_grid27(self):
        """27 m 块的份额/点数面（分布定级口径）：返回
        (share, tot, has_c3, 块边长, 原点 e0/n1)。"""
        k = int(BLOCK27)
        share, tot, has = self._agg_grid(k)
        return share, tot, has, k, (-self.g_half, self.g_half)


# ------------------------------------------------------------------
# 数据源 1：预计算 npz（校准帧）
# ------------------------------------------------------------------

def _shift_fill(a, d_row, d_col, fill):
    """b[i, j] = a[i + d_row, j + d_col]（越界取 fill）。"""
    b = np.full(a.shape, fill, dtype=a.dtype)
    H, W = a.shape
    i0, i1 = max(0, -d_row), min(H, H - d_row)
    j0, j1 = max(0, -d_col), min(W, W - d_col)
    if i1 > i0 and j1 > j0:
        b[i0:i1, j0:j1] = a[i0 + d_row:i1 + d_row,
                            j0 + d_col:j1 + d_col]
    return b


def _grid_from_npz(path, proj):
    side = Path(str(path) + ".json")
    if not side.exists():
        side = Path(path).with_suffix(".json")
    meta = json.loads(side.read_text(encoding="utf-8"))
    z = np.load(path)
    band = z["band"].astype(np.float64)
    tot = z["tot"].astype(np.float64)
    gnd = z["gnd"].astype(np.float64)
    band_c3 = (z["band_c3"].astype(np.float64)
               if "band_c3" in z.files else None)
    mid = (z["mid"].astype(np.float64)
           if "mid" in z.files else None)
    maxh3 = z["maxh"] if "maxh" in z.files else None
    dtm3 = z["dtm"] if "dtm" in z.files else None
    # 锚点对齐（v6.51）：边车带建格中心 lat0/lon0 时，若与本次
    # 渲染帧心不一致，整格按米偏移平移——否则低带特征会随帧心
    # 漂移（QE 按地名出图时帧心被地理编码挪走约 75 m，v6.50 前
    # 的 QE 低带数据整体平移，深绿命中被拖低一半，2026-11-18
    # 冠层覆盖核对时发现）。
    if "lat0" in meta and "lon0" in meta:
        de = (float(meta["lon0"]) - proj.lon0) * proj.kx
        dn = (float(meta["lat0"]) - proj.lat0) * proj.ky
        if abs(de) > 1.0 or abs(dn) > 1.0:
            r1 = (int(round(dn)), int(round(-de)))
            band = _shift_fill(band, *r1, 0.0)
            tot = _shift_fill(tot, *r1, 0.0)
            gnd = _shift_fill(gnd, *r1, 0.0)
            if band_c3 is not None:
                band_c3 = _shift_fill(band_c3, *r1, 0.0)
            if mid is not None:
                mid = _shift_fill(mid, *r1, 0.0)
            st = float(meta.get("d_step", 3.0))
            r3 = (int(round(dn / st)), int(round(-de / st)))
            if maxh3 is not None:
                maxh3 = _shift_fill(maxh3, *r3, -9999.0)
            if dtm3 is not None:
                dtm3 = _shift_fill(
                    dtm3, *r3, float(np.median(dtm3)))
            print(f"  低带格锚点对齐：建格中心 "
                  f"({meta['lat0']}, {meta['lon0']}) 与帧心差 "
                  f"({de:+.0f}, {dn:+.0f}) m，已平移校正")
    else:
        print("  低带格锚点对齐：边车无 lat0/lon0 建格中心，"
              "按帧心解释——若建格中心与帧心不一致将整体漂移，"
              "请为该 npz 补写边车锚点")
    return LowBandGrid(
        proj.lat0, proj.lon0, proj.kx, proj.ky, proj._cos, proj._sin,
        band=band, tot=tot, gnd=gnd, band_c3=band_c3,
        maxh3=maxh3, dtm3=dtm3,
        g_half=meta.get("g_half", 615.0),
        d_half=meta.get("d_half", 645.0),
        d_step=meta.get("d_step", 3.0),
        has_c3=("band_c3" in z.files),
        source_note=f"预计算点云特征格（{Path(path).name}）",
        mid=mid)


# ------------------------------------------------------------------
# 数据源 2：LAS/LAZ 瓦片现算（协议同 stageBC 流式版）
# ------------------------------------------------------------------

def _grid_from_las(dirpath, proj, half_w, half_h):
    import laspy
    from pyproj import Transformer
    from scipy import ndimage as ndi

    files = sorted(Path(dirpath).glob("*.las")) + \
        sorted(Path(dirpath).glob("*.laz"))
    if not files:
        return None
    # 图框真北包络（e/n）+ 30 m 余量
    corners = [proj.inverse(sx * half_w, sy * half_h)
               for sx in (-1, 1) for sy in (-1, 1)]
    lats = [c[0] for c in corners]
    lons = [c[1] for c in corners]
    zone = int((proj.lon0 + 180) // 6) + 1
    tf = Transformer.from_crs(f"EPSG:{26900 + zone}", "EPSG:4326",
                              always_xy=True)
    tf_inv = Transformer.from_crs("EPSG:4326", f"EPSG:{26900 + zone}",
                                  always_xy=True)
    sel = []
    for f in files:
        try:
            with laspy.open(str(f)) as fh:
                mn, mx = fh.header.mins, fh.header.maxs
            lo1, la1 = tf.transform(mn[0], mn[1])
            lo2, la2 = tf.transform(mx[0], mx[1])
            if (max(lo1, lo2) < min(lons) - 0.002
                    or min(lo1, lo2) > max(lons) + 0.002
                    or max(la1, la2) < min(lats) - 0.002
                    or min(la1, la2) > max(lats) + 0.002):
                continue
            sel.append(f)
        except Exception:
            continue
    if not sel:
        return None
    # 栅格几何：以图心为原点的对称画布（与 npz 路径同约定）：
    # 1 m 格半幅 g_half、3 m 格半幅 d_half，row0 均为北。
    es = [(lo - proj.lon0) * proj.kx for lo in lons]
    ns = [(la - proj.lat0) * proj.ky for la in lats]
    half = max(abs(min(es)), abs(max(es)), abs(min(ns)),
               abs(max(ns))) + 40.0
    S = int(math.ceil(2 * half))
    e0, n1 = -S / 2.0, S / 2.0              # 1 m 格原点（西、北）
    W = H = S
    step3 = 3.0
    S3 = int(math.ceil(S / step3))
    d_half = S3 * step3 / 2.0
    e03, n13 = -d_half, d_half
    W3 = H3 = S3
    dtm = np.full((H3, W3), np.inf)
    # ---- pass 1：DTM（class 2 的 3 m 格最小高）----
    for f in sel:
        with laspy.open(str(f)) as fh:
            for pts in fh.chunk_iterator(4_000_000):
                m = pts.classification == 2
                if not m.any():
                    continue
                lon, lat = tf.transform(pts.x[m], pts.y[m])
                e = (lon - proj.lon0) * proj.kx
                n = (lat - proj.lat0) * proj.ky
                ix = np.floor((e - e03) / step3).astype(int)
                iy = np.floor((n13 - n) / step3).astype(int)
                ok = (ix >= 0) & (ix < W3) & (iy >= 0) & (iy < H3)
                np.minimum.at(dtm, (iy[ok], ix[ok]), pts.z[m][ok])
    fill = float(np.isfinite(dtm).mean())
    if fill < 0.05:
        return None
    miss = ~np.isfinite(dtm)
    inds = ndi.distance_transform_edt(
        miss, return_distances=False, return_indices=True)
    dtm_f = ndi.uniform_filter(dtm[tuple(inds)], size=3)
    # ---- pass 2：计数格 ----
    band = np.zeros((H, W))
    tot = np.zeros((H, W))
    gnd = np.zeros((H, W))
    mid = np.zeros((H, W))
    bc3 = np.zeros((H, W))
    band3 = np.zeros((H3, W3))
    maxh = np.full((H3, W3), -np.inf)
    has_c3 = False
    for f in sel:
        with laspy.open(str(f)) as fh:
            for pts in fh.chunk_iterator(4_000_000):
                lon, lat = tf.transform(pts.x, pts.y)
                e = (lon - proj.lon0) * proj.kx
                n = (lat - proj.lat0) * proj.ky
                gx = (e - e03) / step3 - 0.5
                gy = (n13 - n) / step3 - 0.5
                h = pts.z - ndi.map_coordinates(
                    dtm_f, [gy, gx], order=1, mode="nearest")
                ix = np.floor(e - e0).astype(int)
                iy = np.floor(n1 - n).astype(int)
                ok = (ix >= 0) & (ix < W) & (iy >= 0) & (iy < H)
                if not ok.any():
                    continue
                np.add.at(tot, (iy[ok], ix[ok]), 1.0)
                inb = ok & (h >= BAND_LO) & (h <= BAND_HI)
                np.add.at(band, (iy[inb], ix[inb]), 1.0)
                inm = ok & (h >= 2.0) & (h < 6.0)
                np.add.at(mid, (iy[inm], ix[inm]), 1.0)
                gm = ok & (pts.classification == 2)
                np.add.at(gnd, (iy[gm], ix[gm]), 1.0)
                cm = ok & (pts.classification == 3)
                if cm.any():
                    has_c3 = True
                    np.add.at(bc3, (iy[cm], ix[cm]), 1.0)
                ix3 = np.floor((e - e03) / step3).astype(int)
                iy3 = np.floor((n13 - n) / step3).astype(int)
                ok3 = (ix3 >= 0) & (ix3 < W3) & (iy3 >= 0) & (iy3 < H3)
                inb3 = ok3 & (h >= BAND_LO) & (h <= BAND_HI)
                np.add.at(band3, (iy3[inb3], ix3[inb3]), 1.0)
                np.maximum.at(maxh, (iy3[ok3], ix3[ok3]), h[ok3])
    maxh[~np.isfinite(maxh)] = -999.0
    return LowBandGrid(
        proj.lat0, proj.lon0, proj.kx, proj.ky, proj._cos, proj._sin,
        band=band, tot=tot, gnd=gnd,
        band_c3=bc3 if has_c3 else None,
        maxh3=maxh, dtm3=dtm_f,
        g_half=S / 2.0, d_half=d_half,
        d_step=step3, has_c3=has_c3,
        source_note=(f"LAS 现算（{len(sel)} 瓦片，DTM 地面填充 "
                     f"{fill:.0%}，class 3 "
                     f"{'有' if has_c3 else '无'})"),
        mid=mid)


def load_grid(proj, half_w, half_h):
    """按数据源顺序取本图框的低带格；无覆盖返回 (None, 原因)。

    数据源顺序：环境变量 npz → 环境变量 LAS 目录 → **随包
    lidar_data/ 自动发现**（v6.52：按边车锚点与帧心的距离
    选最近的一格——v6.51 及以前低带只认环境变量，出厂包
    里从未真正启用过低带，这是当晚投诉的根源）。"""
    npz = os.environ.get("ORIMAP_LIDAR_NPZ")
    if npz and Path(npz).exists():
        try:
            return _grid_from_npz(npz, proj), None
        except Exception as e:
            return None, f"预计算格读取失败（{e}）"
    d = os.environ.get("ORIMAP_LIDAR_DIR")
    if d and Path(d).is_dir():
        try:
            g = _grid_from_las(d, proj, half_w, half_h)
            if g is not None:
                return g, None
            return None, "LAS 目录无瓦片覆盖本图框"
        except Exception as e:
            return None, f"LAS 现算失败（{e}）"
    # 随包自动发现：lidar_data/*.npz（边车带 lat0/lon0）
    _cands = []
    for _base in (Path(__file__).resolve().parent,
                  Path.cwd()):
        _dd = _base / "lidar_data"
        if _dd.is_dir():
            _cands += sorted(_dd.glob("*.npz"))
    # 集成轮（2026-11-25）：同锚并列候选里优先带
    # ground_model=M1-TIN 戳的格——M1 零点格与旧格同建格
    # 锚点（49.2417, -123.112），纯按距离无法分辨；近并列
    # （≤2 m）内 M1 戳优先，距离差更大时仍按距离选。
    _infos = []
    for _p in _cands:
        try:
            _meta = json.loads(
                Path(str(_p) + ".json").read_text(
                    encoding="utf-8"))
            _de = (_meta["lon0"] - proj.lon0) * proj.kx
            _dn = (_meta["lat0"] - proj.lat0) * proj.ky
            _dist = math.hypot(_de, _dn)
        except Exception:
            continue
        _infos.append((_dist,
                        str(_meta.get("ground_model", ""))
                        .startswith("M1"), _p, _meta))
    _best, _best_m = None, 1000.0
    if _infos:
        _min_d = min(_d for _d, _m1, _p, _m in _infos)
        _pool = [_t for _t in _infos if _t[0] <= _min_d + 2.0]
        _pool.sort(key=lambda _t: (not _t[1], _t[0]))
        _best_m, _is_m1, _best, _best_meta = _pool[0]
    if _best is not None:
        # v6.62 覆盖门：最近格的锚点距帧心超过「格半宽 +
        # 帧半对角」时，格足迹与本图框无交叠——不启用。
        # 旧口径只按距离取最近格：UBC 曾取到 3,488 m 外
        # 的 cloud2022-kew.npz，平移 (+3349,-973) m 后
        # 超出 1230 格宽、译出全零格，低带裁决 0/35 面
        # 有覆盖却无任何公告。QE/KEW（距 0）不受影响；
        # 显式 ORIMAP_LIDAR_NPZ/DIR 不走此门（用户配置
        # 优先，LAS 目录路径自带覆盖检查）。
        _g_half = float(_best_meta.get("g_half", 615.0))
        _frame_half = math.hypot(half_w, half_h)
        if _best_m > _g_half + _frame_half:
            return None, (f"随包低带格 {_best.name} 锚点"
                          f"距帧心 {_best_m:.0f} m，格半宽 "
                          f"{_g_half:.0f} m 不覆盖本图框（帧"
                          f"半对角 {_frame_half:.0f} m）——"
                          f"未启用；本图无点云低带数据")
        try:
            _g = _grid_from_npz(str(_best), proj)
            print(f"  低带格自动发现：{_best.name}"
                  f"（随包 lidar_data，锚点距帧心 "
                  f"{_best_m:.0f} m）")
            return _g, None
        except Exception as e:
            return None, f"随包预计算格读取失败（{e}）"
    return None, ("未配置点云数据源（环境变量未设、随包 "
                  "lidar_data 无覆盖本图框的格）")


# ------------------------------------------------------------------
# 裁决
# ------------------------------------------------------------------

def _ladder(share):
    """林分份额 → (默认档, 是否决定区)。"""
    if math.isnan(share):
        return None, False
    if share <= DECISIVE_405:
        return 405, True
    if share >= DECISIVE_408:
        return 408, True
    if share < LADDER_406:
        return 405, False
    if share < LADDER_408:
        return 406, False
    return 408, False


def _zone_of(share):
    """27 m 块份额 → 区（0=405 区 / 1=406 区 / 2=408 区）。"""
    if share < LADDER_406:
        return 0
    if share < LADDER_408:
        return 1
    return 2


_ZONE_GRADE = (405, 406, 408)


def _stand_blocks(grid, poly_en):
    """林分内的 27 m 块清单：返回 (zones 窗口数组, vals, (i0, j0),
    k, (e0, n1))；vals 为 (a, b, share, tot, zone) 列表，(a, b)
    是窗口内相对行列。块以中心落入林分计入。"""
    from shapely.geometry import Point

    share, tot, _has, k, (e0, n1) = grid.block_grid27()
    minx, miny, maxx, maxy = poly_en.bounds
    j0 = max(0, int(math.floor((minx - e0) / k)))
    j1 = min(share.shape[1], int(math.ceil((maxx - e0) / k)))
    i0 = max(0, int(math.floor((n1 - maxy) / k)))
    i1 = min(share.shape[0], int(math.ceil((n1 - miny) / k)))
    if i1 <= i0 or j1 <= j0:
        return None
    zones = np.full((i1 - i0, j1 - j0), -1, dtype=int)
    vals = []
    for a in range(i1 - i0):
        for b in range(j1 - j0):
            t = float(tot[i0 + a, j0 + b])
            if t <= 0:
                continue
            s = float(share[i0 + a, j0 + b])
            if math.isnan(s):
                continue
            cx = e0 + (j0 + b + 0.5) * k
            cy = n1 - (i0 + a + 0.5) * k
            if not poly_en.contains(Point(cx, cy)):
                continue
            z = _zone_of(s)
            zones[a, b] = z
            vals.append((a, b, s, t, z))
    if not vals:
        return None
    return zones, vals, (i0, j0), k, (e0, n1)


def _seed_clusters(zones):
    """异质林分的种子簇：低区/高区的连通簇，满足簇大小门
    （≥ SEG_MIN_CLUSTER 且该区占比 ≥ SEG_FRAC 或簇 ≥
    SEG_ABS_CLUSTER 块）者列为可切出种子。返回
    [(zone, {(a, b), ...}), ...]。不做最近簇填充——填充会
    把异质块摊进子林分、稀释其主导区（探针确诊：巨林分低
    簇被摊薄后主导占比跌破翻级门，细分形同虚设）。"""
    from scipy import ndimage as ndi

    n = int((zones >= 0).sum())
    if n < SEG_MIN_BLOCKS:
        return None
    out = []
    for zval in (0, 2):
        lab, cnt = ndi.label(zones == zval,
                             structure=np.ones((3, 3)))
        zone_frac = float((zones == zval).sum()) / n
        for c in range(1, cnt + 1):
            cells = {(int(a), int(b))
                     for a, b in zip(*np.nonzero(lab == c))}
            if len(cells) >= SEG_MIN_CLUSTER and (
                    zone_frac >= SEG_FRAC
                    or len(cells) >= SEG_ABS_CLUSTER):
                out.append((zval, cells))
    return out or None


def _blocks_poly(cells, org, k, e0n1, poly_en):
    """块集合 → 面（块框并集 ∩ 林分面），真北坐标。"""
    from shapely.geometry import box as shp_box
    from shapely.ops import unary_union

    i0, j0 = org
    e0, n1 = e0n1
    boxes = []
    for a, b in cells:
        ce0 = e0 + (j0 + b) * k
        cn1 = n1 - (i0 + a) * k
        boxes.append(shp_box(ce0, cn1 - k, ce0 + k, cn1))
    if not boxes:
        return None
    u = unary_union(boxes).intersection(poly_en)
    return None if u.is_empty else u


def _dist_grade(vals):
    """块分布 → (主导区定级, 是否决定性, 各区占比 dict)。"""
    n = len(vals)
    frac = {0: 0.0, 1: 0.0, 2: 0.0}
    for _a, _b, _s, _t, z in vals:
        frac[z] += 1.0 / n
    top = max(frac, key=lambda z: frac[z])
    return _ZONE_GRADE[top], frac[top] >= PLURALITY_DECISIVE, frac


def _apply_dist_grade(r, vals, stats, seg_note=""):
    """分布定级的应用规则（与聚合口径同构：先验/实勘只标注；
    差两档且主导明确才翻级；差一档决定区倾斜、居中区未定对）。"""
    lad, decisive, frac = _dist_grade(vals)
    cur = _RUNG.get(r["kind"])
    if cur is None or cur == 410:
        return
    note = (f"；点云低带（L3，分布定级）：27 m 块 {len(vals)} 个，"
            f"405 区 {frac[0]:.0%} / 406 区 {frac[1]:.0%} / "
            f"408 区 {frac[2]:.0%} → 主导 {lad}"
            f"{'（决定性）' if decisive else ''}{seg_note}")
    if r.get("field_override") or r.get("prior_ignited"):
        r["evidence"] += note + "（先验/实勘已定级，低带仅标注）"
        if lad >= 408 and cur <= 405:
            r["survey_emit"] = True
            stats["conflicts"] += 1
            r["evidence"] += ("；低带与定级冲突（低带重级 vs "
                              "405），立项复核")
        return
    stats["dist_graded"] += 1
    if lad == cur:
        r["evidence"] += note + "（低带与结构级一致）"
        return
    rung_diff = abs(_RUNG_IDX[lad] - _RUNG_IDX[cur])
    if rung_diff >= 2:
        if decisive or frac[{405: 0, 406: 1, 408: 2}[lad]] >= 0.50:
            r["kind"] = _kind_for(r["kind"], lad)
            r["lb_applied"] = "ladder-dist"
            r["survey_emit"] = True
            r["evidence"] += note + (f"（低带分布定默认级 {lad}）")
            stats["ladder_set"] += 1
        else:
            r["survey_emit"] = True
            r["evidence"] += note + "（分布分裂、两档对立，立项复核）"
            stats["boundary_pairs"] += 1
    elif decisive:
        r["kind"] = _kind_for(r["kind"], lad)
        r["lb_applied"] = "tilt-dist"
        r["survey_emit"] = True
        r["evidence"] += note + (f"（低带决定区，倾斜至 {lad}）")
        stats["tilted"] += 1
    elif {lad, cur} in ({406, 408}, {405, 406}):
        r["survey_emit"] = True
        r["evidence"] += note + "（未定对，低带居中、入实勘）"
        stats["boundary_pairs"] += 1
    else:
        r["evidence"] += note


def _find_candidates(grid, poly_en, share9, has_c3, e0, n1, k):
    """面内 9 m 格门限聚类 → 410 候选（真北坐标面列表）。"""
    from scipy import ndimage as ndi
    from shapely.geometry import box as shp_box
    from shapely.ops import unary_union
    gate = GATE410_C3 if has_c3 else GATE410_HB
    gate_hi = GATE410_C3_HI if has_c3 else GATE410_HB_HI
    minx, miny, maxx, maxy = poly_en.bounds
    # share9 的格 (i, j)：e ∈ [e0 + j*k, ...)，n ∈ [n1 - (i+1)*k, ...)
    j0 = max(0, int(math.floor((minx - e0) / k)))
    j1 = min(share9.shape[1], int(math.ceil((maxx - e0) / k)))
    i0 = max(0, int(math.floor((n1 - maxy) / k)))
    i1 = min(share9.shape[0], int(math.ceil((n1 - miny) / k)))
    if i1 <= i0 or j1 <= j0:
        return []
    sub = share9[i0:i1, j0:j1]
    hit = np.nan_to_num(sub, nan=0.0) >= gate
    if not hit.any():
        return []
    lab, n = ndi.label(hit, structure=np.ones((3, 3)))
    out = []
    for c in range(1, n + 1):
        cells = (lab == c)
        if cells.sum() < CAND_MIN_CELLS:
            continue
        boxes = []
        ii, jj = np.nonzero(cells)
        for a, b in zip(ii, jj):
            ce0 = e0 + (j0 + b) * k
            cn1 = n1 - (i0 + a) * k
            boxes.append(shp_box(ce0, cn1 - k, ce0 + k, cn1))
        u = unary_union(boxes).intersection(poly_en)
        if u.is_empty or u.area < 100.0:
            continue
        vals = sub[cells]
        out.append({
            "poly_en": u,
            "area": float(u.area),
            "max_share": float(np.nanmax(vals)),
            "mean_share": float(np.nanmean(vals)),
            "high_conf": bool((vals >= gate_hi).any()),
            "caliber": "c3" if has_c3 else "height-band",
        })
    return out


def apply_lowband(records, grid):
    """就地裁决 canopy records，返回 (stats, candidates)。

    candidates 的 poly 已转回引擎图面坐标，供立项与诊断图用。
    """
    stats = {"stands": 0, "covered": 0, "gate_unknown": 0,
             "ladder_set": 0, "tilted": 0, "boundary_pairs": 0,
             "candidates": 0, "cand_high": 0, "conflicts": 0,
             "segmented": 0, "dist_graded": 0,
             "caliber": "c3" if grid.has_c3 else "height-band"}
    share9, has_c3, k, (e0, n1) = grid.share_grid9()
    candidates = []
    ri = 0
    while ri < len(records):
        r = records[ri]
        ri += 1
        if r.get("source") != "canopy":
            continue
        stats["stands"] += 1
        poly_en = grid.poly_to_en(r["poly"])
        feats = grid.unit_feats(poly_en)
        if feats is None or feats["coverage"] < COVER_MIN:
            r["lb_status"] = "no_coverage"
            continue
        stats["covered"] += 1
        share = (feats.get("lb_share_c3") if has_c3
                 else feats.get("lb_share"))
        if share is None:
            share = feats.get("lb_share")
        r["lb"] = {kk: (None if (isinstance(vv, float)
                                 and math.isnan(vv)) else round(vv, 4))
                  for kk, vv in feats.items()}
        if feats["gnd_dens"] < GND_GATE:
            r["lb_status"] = "gate_unknown"
            stats["gate_unknown"] += 1
            r["evidence"] += ("；点云低带：地面回波不足"
                              f"（{feats['gnd_dens']:.2f}/m² < "
                              "0.15），低带读数不可信、未参与裁决")
            continue
        r["lb_status"] = "ok"
        # ---- 410 候选（只立项、不定级）----
        for cand in _find_candidates(grid, poly_en, share9, has_c3,
                                     e0, n1, k):
            cand["poly"] = grid.poly_to_xy(cand.pop("poly_en"))
            cand["stand_kind"] = r["kind"]
            candidates.append(cand)
            stats["candidates"] += 1
            if cand["high_conf"]:
                stats["cand_high"] += 1
        # ---- 定级：分布口径优先（v6.43），小林分回退聚合 ----
        blocks = _stand_blocks(grid, poly_en)
        if blocks is not None and len(blocks[1]) >= DIST_MIN_BLOCKS:
            zones, vals, org, bk, e0n1 = blocks
            clusters = _seed_clusters(zones)
            if clusters:
                cellmap = {(a, b): (a, b, s, t, z)
                           for a, b, s, t, z in vals}
                carved = set()
                subs = []
                for _zone, cells in clusters:
                    sub_poly_en = _blocks_poly(cells, org, bk,
                                               e0n1, poly_en)
                    if (sub_poly_en is None
                            or sub_poly_en.area < 300.0):
                        continue
                    nr = dict(r)
                    nr["poly"] = grid.poly_to_xy(sub_poly_en)
                    nr["lb"] = dict(r.get("lb") or {})
                    nr["lb_segment"] = True
                    _apply_dist_grade(
                        nr, [cellmap[c] for c in cells
                             if c in cellmap], stats,
                        seg_note="；林分按低带异质性切出")
                    subs.append(nr)
                    carved |= cells
                if subs:
                    rest = [v for v in vals
                            if (v[0], v[1]) not in carved]
                    if rest:
                        # 母林分保留原面、按剩余块定级；子面
                        # 紧随其后入列（绘制层序在上）。
                        _apply_dist_grade(
                            r, rest, stats,
                            seg_note="；切出子面后按剩余块定级")
                        records[ri:ri] = subs
                        ri += len(subs)
                    else:
                        records[ri - 1:ri] = subs
                    stats["segmented"] += 1
                    continue
            _apply_dist_grade(r, vals, stats)
            continue
        # ---- 默认级阶梯 / 倾斜（聚合口径回退） ----
        lad, decisive = _ladder(share)
        if lad is None:
            continue
        cur = _RUNG.get(r["kind"])
        if cur is None or cur == 410:
            continue
        cal = "lb_share_c3" if has_c3 else "lb_share"
        note = (f"；点云低带（L3）：林分 {cal}={share:.3f}、"
                f"lb_dens={feats['lb_dens']:.1f}/m²、"
                f"地面 {feats['gnd_dens']:.1f}/m²")
        if r.get("field_override") or r.get("prior_ignited"):
            # 先验/实勘在先：只标注；低带重级与 405 定级正面
            # 冲突时立项复核（不改级）。
            r["evidence"] += note + "（先验/实勘已定级，低带仅标注）"
            if lad >= 408 and cur <= 405:
                r["survey_emit"] = True
                stats["conflicts"] += 1
                r["evidence"] += ("；低带与定级冲突（低带重级 vs "
                                  "405），立项复核")
            continue
        if lad == cur:
            r["evidence"] += note + "（低带与结构级一致）"
            continue
        rung_diff = abs(_RUNG_IDX[lad] - _RUNG_IDX[cur])
        if rung_diff >= 2:              # 405 ↔ 408：低带胜
            r["kind"] = _kind_for(r["kind"], lad)
            r["lb_applied"] = "ladder"
            r["survey_emit"] = True
            r["evidence"] += note + (f"（低带定默认级 {lad}："
                                     "身高带实测压过冠形结构推断）")
            stats["ladder_set"] += 1
        elif decisive:                  # 差一档且决定区：倾斜
            r["kind"] = _kind_for(r["kind"], lad)
            r["lb_applied"] = "tilt"
            r["survey_emit"] = True
            r["evidence"] += note + (f"（低带决定区，倾斜至 {lad}）")
            stats["tilted"] += 1
        elif {lad, cur} == {406, 408}:  # 居中区：未定对立项
            r["survey_emit"] = True
            r["evidence"] += note + "（406/408 未定对，低带居中、入实勘）"
            stats["boundary_pairs"] += 1
        else:
            r["evidence"] += note
    return stats, candidates


# ------------------------------------------------------------------
# 簇化（v6.44，QE 红圈对照 R1/R2/R3）：林分不再整面平涂——
# 以 9 m 格实测信号（冠层高度 ∪ 低带份额）切出植被簇，簇间
# 留空隙（底图开阔地透出 = 白色收缩）、贴路 3 m 通过带不并
# 入簇（份额达绿篱级 ≥0.06 者除外：那是种在路边的实体篱）。
# 簇按簇内份额各自定级（_zone_of 封顶 408——410 永不自动
# 定级）；先验点火的林分只切形不改级；实勘定级
# （field_override）与 410 已定级面整段跳过。
# ------------------------------------------------------------------
CLUMP_MIN_CELLS = 2
CLUMP_MIN_AREA = 120.0
CLUMP_MIN_STAND_CELLS = 4
VERGE_M = 3.0
VERGE_KEEP_SHARE = 0.06
ROADSIDE_M = 13.5            # 贴路判定带宽（贴路小簇则）
SMALL_GROUP_MAX_AREA = 400.0  # 大于此且贴路的大簇须在鞍部分小簇
CANOPY_MIN_H = 2.0


def _canopy9_window(grid, i0, i1, j0, j1, k, e0, n1):
    """9 m 窗口内的冠层存在面（maxh3 按坐标重采样取大）。"""
    mh = grid.maxh3
    out = np.zeros((i1 - i0, j1 - j0), dtype=bool)
    if mh is None:
        return out
    d, st = grid.d_half, grid.d_step
    for a in range(i1 - i0):
        n_hi = n1 - (i0 + a) * k
        n_lo = n_hi - k
        i3a = max(0, int(math.floor((d - (n_hi + st / 2)) / st)))
        i3b = min(mh.shape[0],
                  int(math.ceil((d - (n_lo - st / 2)) / st)))
        if i3b <= i3a:
            continue
        for b in range(j1 - j0):
            e_lo = e0 + (j0 + b) * k
            e_hi = e_lo + k
            j3a = max(0, int(math.floor((e_lo - st / 2 + d) / st)))
            j3b = min(mh.shape[1],
                      int(math.ceil((e_hi + st / 2 + d) / st)))
            if j3b <= j3a:
                continue
            win = mh[i3a:i3b, j3a:j3b]
            win = win[win > -900]
            if win.size and float(np.nanmax(win)) >= CANOPY_MIN_H:
                out[a, b] = True
    return out


def _slope3_grid(grid):
    """dtm3 坡度幅值格（陡岸判定用，缓存于 grid 对象）。"""
    got = getattr(grid, "_slope3", None)
    if got is not None:
        return got
    dtm = np.where(grid.dtm3 > -900, grid.dtm3, np.nan)
    if not np.isfinite(dtm).any():
        grid._slope3 = None
        return None
    fill = float(np.nanmean(dtm))
    gy, gx = np.gradient(np.nan_to_num(dtm, nan=fill),
                         grid.d_step)
    grid._slope3 = np.hypot(gx, gy)
    return grid._slope3


def _bank9_window(grid, i0, i1, j0, j1, k, e0, n1):
    """9 m 窗口内的陡岸格：窗口内 dtm3 坡度最大值 ≥0.35
    （约 1 m 落差/3 m）且有冠层（maxh3 ≥ CANOPY_MIN_H）。
    与 _canopy9_window 同坐标口径。"""
    out = np.zeros((i1 - i0, j1 - j0), dtype=bool)
    slope = _slope3_grid(grid)
    mh = grid.maxh3
    if slope is None or mh is None:
        return out
    d, st = grid.d_half, grid.d_step
    for a in range(i1 - i0):
        n_hi = n1 - (i0 + a) * k
        n_lo = n_hi - k
        i3a = max(0, int(math.floor((d - (n_hi + st / 2)) / st)))
        i3b = min(slope.shape[0],
                  int(math.ceil((d - (n_lo - st / 2)) / st)))
        if i3b <= i3a:
            continue
        for b in range(j1 - j0):
            e_lo = e0 + (j0 + b) * k
            e_hi = e_lo + k
            j3a = max(0, int(math.floor((e_lo - st / 2 + d) / st)))
            j3b = min(slope.shape[1],
                      int(math.ceil((e_hi + st / 2 + d) / st)))
            if j3b <= j3a:
                continue
            swin = slope[i3a:i3b, j3a:j3b]
            mwin = mh[i3a:i3b, j3a:j3b]
            mwin = mwin[mwin > -900]
            if swin.size and mwin.size \
                    and float(np.nanmax(swin)) >= 0.35 \
                    and float(np.nanmax(mwin)) >= CANOPY_MIN_H:
                out[a, b] = True
    return out


def _chaikin_ring(coords, rounds=2):
    """闭合环 Chaikin 切角（簇界平滑用）。"""
    pts = [np.asarray(p, float) for p in coords[:-1]]
    for _ in range(rounds):
        if len(pts) < 3:
            break
        out = []
        for i in range(len(pts)):
            p, q = pts[i], pts[(i + 1) % len(pts)]
            out.append(0.75 * p + 0.25 * q)
            out.append(0.25 * p + 0.75 * q)
        pts = out
    if not pts:
        return list(coords)
    return [(float(x), float(y)) for x, y in pts] + \
        [(float(pts[0][0]), float(pts[0][1]))]


def _smooth_poly(poly):
    """簇多边形限漂移平滑：Chaikin 两轮去栅格锯齿（连片
    判据——簇界顺地形曲线口径）；面积漂移出 [0.7, 1.15]
    或几何无效时回退原形。"""
    from shapely.geometry import Polygon as _Poly
    from shapely.ops import unary_union as _uu

    def _one(p):
        try:
            q = _Poly(_chaikin_ring(list(p.exterior.coords)),
                      [_chaikin_ring(list(r.coords))
                       for r in p.interiors])
        except Exception:
            return p
        if not q.is_valid:
            q = q.buffer(0)
        if q.is_empty or q.geom_type != "Polygon":
            return p
        if not (0.7 * p.area <= q.area <= 1.15 * p.area):
            return p
        if q.area < p.area:
            # 切角系统性缩面积——绕质心等比还原（上限
            # 1.15 倍边长），保住覆盖不补缝。
            from shapely.affinity import scale as _scale
            s = min(1.15, math.sqrt(p.area / q.area))
            if s > 1.01:
                c = q.centroid
                q2 = _scale(q, xfact=s, yfact=s, origin=(c.x, c.y))
                if q2.is_valid and not q2.is_empty:
                    q = q2
        return q

    parts = LowBandGrid._polygonal_parts(poly)
    if not parts:
        return poly
    return _uu([_one(p) for p in parts])


def carve_clumps(records, grid, path_lines_xy, wildland=False):
    """就地把有低带覆盖的林分切成实测信号簇，返回
    (stats, footprints_xy)。

    wildland 为帧级体制（调用方按林分总面积占帧面积
    ≥35% 判定）：郊野帧全帧走郊野口径——冠层∪低带信
    号、簇下 405 垫底、从不撤销（闭合林冠下低带空是遮
    蔽而非开阔地，v1.6 定律四；KEW 实测教训：地理语境
    把 KEW 标成「公园」，单面指标——冠层 any-hit 份额、
    mean_frac——都分不开公园散树与郊野闭合林，只有帧
    级林冠占比分得开）。

    path_lines_xy 为引擎图面坐标的道路折线（贴路通过带
    用）。records 的替换与 apply_lowband 的林分细分同构：
    子面替换母面、绘制层序即列表序。footprints_xy 是被
    切/撤销林分的原面（图面坐标）——调用方须据此把
    areas 层的旧 OSM 植被面（forest/veg_*）在该足迹内
    挖除，否则簇间空隙会露出旧层白面（实测教训：NE 坡
    簇化后白片依旧，源头是 areas 层 OSM wood 白填）。
    """
    footprints = []
    from scipy import ndimage as ndi
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union

    stats = {"clumped": 0, "clumps": 0, "dissolved": 0}
    if os.environ.get("ORIMAP_LB_DEBUG"):
        import atexit
        atexit.register(lambda: print("CARVE-STATS", stats))
    share9, _has, k, (e0, n1) = grid.share_grid9()
    verge = None
    verge_wide = None
    if path_lines_xy:
        lines_en = [LineString([grid.to_en(x, y) for x, y in cs])
                    for cs in path_lines_xy if len(cs) >= 2]
        if lines_en:
            verge = unary_union([g.buffer(VERGE_M)
                                 for g in lines_en])
            verge_wide = unary_union([g.buffer(ROADSIDE_M)
                                      for g in lines_en])
    ri = 0
    while ri < len(records):
        r = records[ri]
        ri += 1
        if r.get("source") != "canopy" or r.get("lb_status") != "ok":
            continue
        if r.get("field_override") or r.get("lb_clump"):
            continue
        if _RUNG.get(r["kind"]) == 410:
            continue
        poly_en = grid.poly_to_en(r["poly"])
        minx, miny, maxx, maxy = poly_en.bounds
        j0 = max(0, int(math.floor((minx - e0) / k)))
        j1 = min(share9.shape[1], int(math.ceil((maxx - e0) / k)))
        i0 = max(0, int(math.floor((n1 - maxy) / k)))
        i1 = min(share9.shape[0], int(math.ceil((n1 - miny) / k)))
        if i1 <= i0 or j1 <= j0:
            continue
        mask = np.zeros((i1 - i0, j1 - j0), dtype=bool)
        for a in range(i1 - i0):
            cy = n1 - (i0 + a + 0.5) * k
            for b in range(j1 - j0):
                cx = e0 + (j0 + b + 0.5) * k
                if poly_en.contains(Point(cx, cy)):
                    mask[a, b] = True
        if int(mask.sum()) < CLUMP_MIN_STAND_CELLS:
            continue
        sub_share = share9[i0:i1, j0:j1]
        canopy = _canopy9_window(grid, i0, i1, j0, j1, k, e0, n1)
        # 信号口径按语境分（v1.6 上下文先行）：公园/城市——
        # 大树冠下是草坪与园路，簇的存在由低带实测决定；
        # 冠层只在低带无回波（NaN，遮蔽不可见）时作信号。
        # 郊野——冠层本身即植被体，冠层∪低带为信号。
        park_ctx = (not wildland) and \
            r.get("context") in ("公园", "城市")
        if park_ctx:
            # 陡岸密植（v6.52 临摹）：坡面冠层格是成线密植
            # 带的载体——低带在冠层下沉默不等于开阔，岸格
            # 同作信号，免整面被「实测开阔」撤销（QE 停车
            # 场南缘带实证）；定级仍由后段陡岸通则把关。
            bank = _bank9_window(grid, i0, i1, j0, j1, k,
                                 e0, n1)
            sig = mask & ((sub_share >= LADDER_406)
                          | (np.isnan(sub_share) & canopy)
                          | bank)
        else:
            sig = mask & (canopy | (sub_share >= LADDER_406))
        sig_raw = sig
        # 不做闭运算（2026-11-18 连片判据）：闭运算会把
        # ≤1 格宽的可通过空隙桥接成片——判据说「但凡中
        # 间可以通过就要分开」。对角相接的灌木格仍按八连
        # 通同簇（点接触不是通道）；≥1 格宽的通道保持断
        # 开。碎斑由最小簇面积在下游把关。
        if verge is not None:
            keep = np.zeros_like(sig)
            for a, b in zip(*np.nonzero(sig)):
                s = float(sub_share[a, b])
                if not math.isnan(s) and s >= VERGE_KEEP_SHARE:
                    keep[a, b] = True
                    continue
                cx = e0 + (j0 + b + 0.5) * k
                cy = n1 - (i0 + a + 0.5) * k
                if not verge.contains(Point(cx, cy)):
                    keep[a, b] = True
            sig = keep
        lab, cnt = ndi.label(sig, structure=np.ones((3, 3)))
        if park_ctx and verge_wide is not None and cnt \
                and not os.environ.get("ORIMAP_NO_ROADSIDE"):
            # 贴路小簇则（2026-11-18 16:00，Lijian）：旁边
            # 有路/平坦可通行的植被画成一小组一组——公园语
            # 境里紧贴道路的大簇，在弱信号鞍部（低带份额
            # <408 门或仅冠层相连的遮蔽格＝丛间可穿行地
            # 段）再分；无鞍部可分（均匀密丛/绿篱）或强信
            # 号不足半数时保持整簇，不强行切碎。
            new_lab = np.zeros_like(lab)
            nxt = 0
            for c in range(1, cnt + 1):
                cells_c = [(int(a), int(b)) for a, b
                           in zip(*np.nonzero(lab == c))]
                near_road = False
                if len(cells_c) * k * k > SMALL_GROUP_MAX_AREA:
                    for a, b in cells_c:
                        cx = e0 + (j0 + b + 0.5) * k
                        cy = n1 - (i0 + a + 0.5) * k
                        if verge_wide.contains(Point(cx, cy)):
                            near_road = True
                            break
                if not near_road:
                    nxt += 1
                    for a, b in cells_c:
                        new_lab[a, b] = nxt
                    continue
                strong = [(a, b) for a, b in cells_c
                          if not math.isnan(float(sub_share[a, b]))
                          and float(sub_share[a, b]) >= LADDER_408]
                pieces = []
                if len(strong) >= 0.5 * len(cells_c):
                    smask = np.zeros_like(sig)
                    for a, b in strong:
                        smask[a, b] = True
                    slab, scnt = ndi.label(
                        smask, structure=np.ones((3, 3)))
                    pieces = [[(int(a), int(b)) for a, b in
                               zip(*np.nonzero(slab == s))]
                              for s in range(1, scnt + 1)]
                    pieces = [p for p in pieces
                              if len(p) >= CLUMP_MIN_CELLS]
                if len(pieces) >= 2:
                    stats["roadside_splits"] = \
                        stats.get("roadside_splits", 0) + 1
                    for p in pieces:
                        nxt += 1
                        for a, b in p:
                            new_lab[a, b] = nxt
                else:
                    nxt += 1
                    for a, b in cells_c:
                        new_lab[a, b] = nxt
            lab, cnt = new_lab, nxt
        subs = []
        covered = 0.0
        for c in range(1, cnt + 1):
            cells = {(int(a), int(b))
                     for a, b in zip(*np.nonzero(lab == c))}
            if len(cells) < CLUMP_MIN_CELLS:
                continue
            cp = _blocks_poly(cells, (i0, j0), k, (e0, n1), poly_en)
            if cp is None or cp.area < CLUMP_MIN_AREA:
                continue
            cp = _smooth_poly(cp)
            nr = dict(r)
            nr["poly"] = grid.poly_to_xy(cp)
            nr["lb"] = dict(r.get("lb") or {})
            nr["lb_clump"] = True
            if not r.get("prior_ignited"):
                # 定级只用信号格（连通域里的非信号格——如
                # 对角桥格——多是草坪/空地，计入会把簇的均
                # 值份额稀释回 405 区——实测教训）；信号格
                # 无份额（纯遮蔽冠层簇）时回退到全部格。
                grade_cells = [(a, b) for a, b in cells
                               if sig_raw[a, b]] or list(cells)
                vals = [float(sub_share[a, b]) for a, b in grade_cells
                        if not math.isnan(float(sub_share[a, b]))]
                if vals:
                    grade = _ZONE_GRADE[
                        _zone_of(sum(vals) / len(vals))]
                    nr["kind"] = _kind_for(r["kind"], grade)
            nr["evidence"] = (r.get("evidence") or "") + \
                "；簇化（v6.44）：按实测信号切簇、簇间留隙、" \
                "贴路留通过带"
            subs.append(nr)
            covered += cp.area
        import os as _os
        if _os.environ.get("ORIMAP_LB_DEBUG"):
            _cen = poly_en.centroid
            print(f"  CARVE ctx={r.get('context')} kind={r['kind']}"
                  f" cen=({_cen.x:.0f},{_cen.y:.0f})"
                  f" cells={int(mask.sum())} sig={int(sig.sum())}"
                  f" subs={len(subs)} cov={covered:.0f}/"
                  f"{poly_en.area:.0f} prior={bool(r.get('prior_ignited'))}"
                  f" survey={bool(r.get('survey_emit'))}")
        if not subs:
            # 公园/城市语境且低带实测为空阔（有足量实测
            # 格、信号格可忽略：≤1 格或占比 <8%）：该面是
            # 实测的开阔地——整面撤销，底图开阔地透出、
            # 单株树由点层表达（成图口径）。L3 实测压过
            # L2 先验的存在判断（数据新鲜度规则：新数据
            # 为准），故先验/立项标记不挡撤销；405 档的
            # 读图结果不变（开阔地即白/黄底）。
            measured = int((mask & ~np.isnan(sub_share)).sum())
            negligible = int(sig.sum()) <= 1 or \
                float(sig.sum()) < 0.08 * float(mask.sum())
            if park_ctx and negligible \
                    and measured >= CLUMP_MIN_STAND_CELLS:
                footprints.append(r["poly"])
                del records[ri - 1]
                ri -= 1
                stats["dissolved"] += 1
            continue
        if len(subs) == 1 and covered >= 0.92 * poly_en.area:
            continue
        footprints.append(r["poly"])
        if not park_ctx:
            # 郊野：簇间空隙是林地地面（405），不是开阔
            # 地——母面以 405 垫底、簇在其上（KEW 实测：
            # 无垫底时空隙透出开阔地黄，与成图口径冲突）
            base = dict(r)
            base["kind"] = _kind_for(r["kind"], 405)
            base["lb"] = dict(r.get("lb") or {})
            base["lb_clump"] = True
            base["evidence"] = (r.get("evidence") or "") + \
                "；簇化垫底（v6.44）：郊野簇间按 405 林地"
            subs = [base] + subs
        records[ri - 1:ri] = subs
        ri += len(subs) - 1
        stats["clumped"] += 1
        stats["clumps"] += len(subs)
    return stats, footprints


def erode_open_parts(records, grid, min_part=120.0):
    """公园口径回切（v6.54 临摹三轮，Lijian 2026-11-19
    红圈）：冠层源绿面（405/406/408）按 9 m 格实测份额
    回切——份额 ≤ DECISIVE_405（决定性开阔）的格从面内
    切除，只留有灌木信号的斑块。成图口径：开阔坡地是
    开阔地底色＋离散斑块＋点树，不是连片绿席子；树冠
    相连≠地面相连，份额实测开阔处必须露底。无数据格
    （tot=0，NaN）按未知保留、不切。切后各部过
    _smooth_poly 去栅格锯齿（未被切的面也一并平滑边
    缘）。就地替换 records（子面替母面），返回
    (stats, removed_xy)：removed_xy 是被切除的足迹
    （图面坐标），调用方须据此挖除 areas 层旧植被面，
    否则空隙透出旧层。"""
    from shapely.geometry import box as _box
    from shapely.ops import unary_union as _uu
    stats = {"cut": 0, "dropped": 0, "removed_m2": 0.0}
    removed = []
    share9, _has, k, (e0, n1) = grid.share_grid9()
    open_union = getattr(grid, "_open_union", None)
    if open_union is None:
        open_mask = (~np.isnan(share9)) & \
            (share9 <= DECISIVE_405)
        if not open_mask.any():
            grid._open_union = False
            return stats, removed
        ii, jj = np.where(open_mask)
        boxes = []
        for i, j in zip(ii, jj):
            e_lo = e0 + j * k
            n_hi = n1 - i * k
            boxes.append(_box(e_lo, n_hi - k, e_lo + k, n_hi))
        open_union = _uu(boxes)
        grid._open_union = open_union
    if open_union is False:
        return stats, removed
    ri = 0
    while ri < len(records):
        r = records[ri]
        ri += 1
        if r.get("source") != "canopy" \
                or r.get("lb_status") != "ok":
            continue
        if r["kind"] not in ("forest", "veg_slow",
                             "veg_walk"):
            continue
        try:
            pen = grid.poly_to_en(r["poly"])
            if not pen.intersects(open_union):
                sm = _smooth_poly(r["poly"])
                if sm is not None and not sm.is_empty:
                    r["poly"] = sm
                continue
            cut_en = pen.intersection(open_union)
            rest = pen.difference(open_union)
            parts = [grid.poly_to_xy(p)
                     for p in LowBandGrid._polygonal_parts(rest)
                     if p.area >= min_part]
            stats["removed_m2"] += cut_en.area
            removed.append(r["poly"])
            if not parts:
                del records[ri - 1]
                ri -= 1
                stats["dropped"] += 1
                continue
            subs = []
            for p in parts:
                nr = dict(r)
                nr["poly"] = _smooth_poly(p)
                nr["evidence"] = (r.get("evidence") or "") + \
                    "；实测开阔回切（v6.54）：份额≤0.020 的" \
                    "格切除、只留信号斑块"
                subs.append(nr)
            records[ri - 1:ri] = subs
            ri += len(subs) - 1
            stats["cut"] += 1
        except Exception:
            continue
    return stats, removed


def split_by_canopy(records, grid, min_part=120.0,
                    dens_keep=0.30):
    """公园口径冠层分斑（临摹三轮，2026-11-19，Lijian 红
    圈 C1/C2/花园南）：冠层源绿面按树群切分。成图的斑块
    边界跟树群走（每块 = 一组树 + 其下灌木裙），我方冠
    层面源头是 9 m 格 + 30 m 窗 + σ≈9 m 平滑的结构场，
    树群间 4–10 m 的间隙在源头就被桥接成整片绿席。
    本pass 用点云 maxh3（3 m 格最大高度）定冠层域：
    冠层格（≥2.5 m）外扩 3 m 收冠裙、并上 9 m 窗密
    度 ≥0.75 的连续低冠区，面与保留域求交得树群斑
    块；落在间隙里的部分若
    低带份额仍有信号（> DECISIVE_405）自成斑块保留
    （信号优先于几何），无信号才切除并记足迹（调用方
    据此挖 areas 旧层）。无 maxh3 数据时整段跳过。
    就地替换 records，返回 (stats, removed_xy)。"""
    from shapely.geometry import box as _box
    from shapely.geometry import Point as _Pt
    from shapely.ops import unary_union as _uu
    stats = {"split": 0, "dropped": 0, "removed_m2": 0.0,
             "gap_kept": 0}
    removed = []
    maxh3 = getattr(grid, "maxh3", None)
    if maxh3 is None:
        return stats, removed
    keep_union = getattr(grid, "_canopy_keep_union", None)
    if keep_union is None:
        from scipy import ndimage as _ndi
        dh = float(grid.d_half)
        st = float(grid.d_step)
        # 冠层格 = maxh3 ≥ 2.5 m（3 m 格）。保留域 =
        # 冠层格外扩 1 格（3 m，收冠裙）∪ 9 m 窗密度
        # ≥ 0.75 的连续低冠区（防灌木林分在 3 m 格上
        # 斑驳碎裂）；两者皆无的格是间隙（鞍部），约
        # ≥6 m 宽的草坪/空地带能切开。曾试 1 m 格
        # tot−gnd−band 推冠层：gnd 并非全部地面回波、
        # 差值在铺装面上都 ≥1（实测停车场 73% 格命
        # 中），不可用——冠层只认 maxh。
        valid = maxh3 > -900
        crown = valid & (maxh3 >= 2.5)
        cnt = _ndi.uniform_filter(valid.astype(float), size=3,
                                  mode="nearest") * 9.0
        crn = _ndi.uniform_filter(crown.astype(float), size=3,
                                  mode="nearest") * 9.0
        with np.errstate(invalid="ignore", divide="ignore"):
            dens = np.where(cnt >= 8.5,
                            crn / np.maximum(cnt, 1.0), np.nan)
        keep = _ndi.binary_dilation(crown, iterations=1) \
            | ((~np.isnan(dens)) & (dens >= 0.75))
        keep &= _ndi.binary_dilation(valid, iterations=1)
        if not keep.any():
            grid._canopy_keep_union = False
            return stats, removed
        # 行程条带化（同行相邻保留格并成一条 3 m 高长条），
        # 把框数压掉一个量级再求并集
        boxes = []
        for i in range(keep.shape[0]):
            row = keep[i]
            if not row.any():
                continue
            n_hi = dh - i * st
            j = 0
            while j < keep.shape[1]:
                if row[j]:
                    j0 = j
                    while j < keep.shape[1] and row[j]:
                        j += 1
                    boxes.append(_box(-dh + j0 * st, n_hi - st,
                                      -dh + j * st, n_hi))
                else:
                    j += 1
        keep_union = _uu(boxes)
        grid._canopy_keep_union = keep_union
    if keep_union is False:
        return stats, removed
    share9, _has, k9, (e0, n1) = grid.share_grid9()

    def _mean_share(pen):
        minx, miny, maxx, maxy = pen.bounds
        j0 = max(0, int(math.floor((minx - e0) / k9)))
        j1 = min(share9.shape[1],
                 int(math.ceil((maxx - e0) / k9)))
        i0 = max(0, int(math.floor((n1 - maxy) / k9)))
        i1 = min(share9.shape[0],
                 int(math.ceil((n1 - miny) / k9)))
        vals = []
        for a in range(i0, i1):
            for b in range(j0, j1):
                v = share9[a, b]
                if np.isnan(v):
                    continue
                if pen.contains(_Pt(e0 + (b + 0.5) * k9,
                                     n1 - (a + 0.5) * k9)):
                    vals.append(float(v))
        return (sum(vals) / len(vals)) if vals else None

    ri = 0
    while ri < len(records):
        r = records[ri]
        ri += 1
        if r.get("source") != "canopy" \
                or r.get("lb_status") != "ok":
            continue
        if r["kind"] not in ("forest", "veg_slow",
                             "veg_walk"):
            continue
        if r["poly"].area < 600.0:
            continue
        try:
            pen = grid.poly_to_en(r["poly"])
            if not pen.intersects(keep_union):
                continue
            kept_all = LowBandGrid._polygonal_parts(
                pen.intersection(keep_union))
            kept = [grid.poly_to_xy(p) for p in kept_all
                    if p.area >= min_part]
            gap_en = pen.difference(keep_union)
            gap_kept = []
            removed_m2 = sum(p.area for p in kept_all
                             if p.area < min_part)
            for p in LowBandGrid._polygonal_parts(gap_en):
                if p.area < min_part:
                    removed_m2 += p.area
                    continue
                ms = _mean_share(p)
                if ms is None or ms > DECISIVE_405:
                    gap_kept.append(grid.poly_to_xy(p))
                else:
                    removed_m2 += p.area
            n_sub = len(kept) + len(gap_kept)
            if n_sub <= 1 and removed_m2 <= 0:
                continue
            if removed_m2 > 0:
                stats["removed_m2"] += removed_m2
            removed.append(r["poly"])
            subs = []
            for p in kept + gap_kept:
                nr = dict(r)
                nr["poly"] = _smooth_poly(p)
                nr["evidence"] = (r.get("evidence") or "") + \
                    "；冠层密度分斑（临摹三轮）：按 9 m 窗" \
                    "冠层密度鞍部切分树群斑块，间隙无信号" \
                    "处露底、有信号处自成斑块"
                subs.append(nr)
            if not subs:
                del records[ri - 1]
                ri -= 1
                stats["dropped"] += 1
                continue
            records[ri - 1:ri] = subs
            ri += len(subs) - 1
            stats["split"] += 1
            stats["gap_kept"] += len(gap_kept)
        except Exception:
            continue
    return stats, removed


def canopy_fraction(grid, poly_xy):
    """面内冠层格占比（maxh3 ≥ CANOPY_MIN_H，有效格为
    分母）；无数据返回 None。修复批 5 地面层判据。"""
    mh = grid.maxh3
    if mh is None:
        return None
    try:
        from PIL import Image, ImageDraw
        pen = grid.poly_to_en(poly_xy)
        d, st = grid.d_half, grid.d_step
        minx, miny, maxx, maxy = pen.bounds
        j0 = max(0, int(math.floor((minx + d) / st)))
        j1 = min(mh.shape[1],
                 int(math.ceil((maxx + d) / st)))
        i0 = max(0, int(math.floor((d - maxy) / st)))
        i1 = min(mh.shape[0],
                 int(math.ceil((d - miny) / st)))
        if j1 <= j0 or i1 <= i0:
            return None
        img = Image.new("1", (j1 - j0, i1 - i0), 0)
        dr = ImageDraw.Draw(img)

        def px(e, n):
            return ((e + d) / st - j0, (d - n) / st - i0)

        for p in LowBandGrid._polygonal_parts(pen):
            dr.polygon([px(e, n) for e, n
                        in p.exterior.coords], fill=1)
        mask = np.asarray(img, dtype=bool)
        if not mask.any():
            return None
        win = mh[i0:i1, j0:j1]
        valid = (win > -900) & mask
        if not valid.any():
            return None
        return float(((win >= CANOPY_MIN_H)
                      & valid).sum() / valid.sum())
    except Exception:
        return None


def slope_mean(grid, poly_xy):
    """面内 dtm3 坡度均值；无数据返回 None。陡岸守卫用
    （与证据文本无关的几何判据，canopy/areas 两路通用）。"""
    sl = _slope3_grid(grid)
    if sl is None:
        return None
    try:
        from PIL import Image, ImageDraw
        pen = grid.poly_to_en(poly_xy)
        d, st = grid.d_half, grid.d_step
        minx, miny, maxx, maxy = pen.bounds
        j0 = max(0, int(math.floor((minx + d) / st)))
        j1 = min(sl.shape[1],
                 int(math.ceil((maxx + d) / st)))
        i0 = max(0, int(math.floor((d - maxy) / st)))
        i1 = min(sl.shape[0],
                 int(math.ceil((d - miny) / st)))
        if j1 <= j0 or i1 <= i0:
            return None
        img = Image.new("1", (j1 - j0, i1 - i0), 0)
        dr = ImageDraw.Draw(img)

        def px(e, n):
            return ((e + d) / st - j0, (d - n) / st - i0)

        for p in LowBandGrid._polygonal_parts(pen):
            dr.polygon([px(e, n) for e, n
                        in p.exterior.coords], fill=1)
        mask = np.asarray(img, dtype=bool)
        if not mask.any():
            return None
        vals = sl[i0:i1, j0:j1][mask]
        vals = vals[np.isfinite(vals)]
        if vals.size == 0:
            return None
        return float(vals.mean())
    except Exception:
        return None


def signal_coverage(grid, poly_xy, thr):
    """面被低带信号格（9 m 份额 ≥ thr）覆盖的面积占比。
    树/草地面判定的地面证据：信号稀疏 = 地面不是灌木
    层（草皮/维护地面），与冠层覆盖无关（Lijian 树/草
    规则：先判地面、冠层不决定）。无数据返回 None。"""
    share, has_c3, cell, (gx0, gy1) = grid.share_grid9()
    if not has_c3:
        return None
    pen = grid.poly_to_en(poly_xy)
    if pen is None or pen.is_empty or pen.area <= 0:
        return None
    minx, miny, maxx, maxy = pen.bounds
    j0 = int(max(0, (minx - gx0) // cell))
    j1 = int(min(share.shape[1],
                 np.ceil((maxx - gx0) / cell)))
    i0 = int(max(0, (gy1 - maxy) // cell))
    i1 = int(min(share.shape[0],
                 np.ceil((gy1 - miny) / cell)))
    if j1 <= j0 or i1 <= i0:
        return None
    from shapely.geometry import box as _box
    sub = share[i0:i1, j0:j1]
    # v6.66 item14：面大半落在格外或零填充区（平移带入的
    # 无数据区，share=NaN）时返回 None（未知），不返回 0
    # （实测开阔）——证据缺席≠证据为负（BCCH：格只盖东
    # 侧窄条，医院/南部信号恒零却按「低带已参与定级」
    # 公告）。有限格（tot>0 聚合）足迹覆盖面 <50% 即
    # 未知；≥50% 时维持旧分母（全面积）口径，QE 格内面
    # 有限足迹近全幅、数值不变。
    try:
        _gx1 = gx0 + share.shape[1] * cell
        _gy0 = gy1 - share.shape[0] * cell
        _inside = (minx >= gx0 and maxx <= _gx1
                   and miny >= _gy0 and maxy <= gy1)
        if not (_inside and sub.size
                and float(np.isfinite(sub).mean()) >= 0.9):
            _fin = []
            _fi, _fj = np.where(np.isfinite(sub))
            for a, b in zip(_fi, _fj):
                gx = gx0 + (j0 + b) * cell
                gy = gy1 - (i0 + a) * cell
                _fin.append(_box(gx, gy - cell,
                                 gx + cell, gy))
            if not _fin:
                return None
            from shapely.ops import unary_union as _uu_fin
            _fin_u = _uu_fin(_fin)
            if pen.intersection(_fin_u).area < 0.5 * pen.area:
                return None
    except Exception:
        pass
    boxes = []
    ii, jj = np.where(sub >= thr)
    for a, b in zip(ii, jj):
        gx = gx0 + (j0 + b) * cell
        gy = gy1 - (i0 + a) * cell
        boxes.append(_box(gx, gy - cell, gx + cell, gy))
    if not boxes:
        return 0.0
    from shapely.ops import unary_union as _uu
    u = _uu(boxes)
    u = u.buffer(0) if not u.is_valid else u
    try:
        inter = pen.intersection(u)
        return float(inter.area / pen.area)
    except Exception:
        return None


def shrink_to_grade_signal(records, grid, min_part=120.0):
    """树/草地面层·退绿（修复批 5a，2026-11-19，Lijian
    「植物覆盖要区别树木和草皮」）：先判地面再定绿——
    开阔冠层（<0.5）之下的绿级面（406/408/410），若足
    迹大半没有本级灌木信号，地面本体是草皮：绿只留在
    信号斑块（≥本级 ladder 份额、膨胀 1 格连通）上，
    其余露底，底色由下层草地/开阔地决定，树另以点/
    斑表达。闭合冠层（≥0.5）不动——那是林床，低带看
    不透（遮蔽律）；陡岸升档面不动（岸则已 claim）。
    就地替换 records，返回 (stats, removed_xy)，口径
    同 erode_open_parts（调用方挖 areas 旧层）。"""
    from shapely.geometry import box as _box
    from shapely.ops import unary_union as _uu
    stats = {"shrunk": 0, "dropped": 0, "removed_m2": 0.0}
    removed = []
    share9, _has, k, (e0, n1) = grid.share_grid9()
    thr = {"veg_slow": LADDER_406, "veg_walk": LADDER_408,
           "veg_fight": DECISIVE_408}
    unions = {}
    for kind, t in thr.items():
        m = (~np.isnan(share9)) & (share9 >= t)
        if not m.any():
            unions[kind] = None
            continue
        boxes = []
        ii, jj = np.where(m)
        for i, j in zip(ii, jj):
            e_lo = e0 + j * k
            n_hi = n1 - i * k
            boxes.append(_box(e_lo - k, n_hi - 2 * k,
                              e_lo + 2 * k, n_hi + k))
        unions[kind] = _uu(boxes)
    ri = 0
    while ri < len(records):
        r = records[ri]
        ri += 1
        if r.get("source") != "canopy" \
                or r.get("lb_status") != "ok":
            continue
        if r["kind"] not in thr:
            continue
        if "陡岸" in (r.get("evidence") or ""):
            continue
        u = unions[r["kind"]]
        if u is None:
            continue
        try:
            # 地面优先（r19 复查定案）：不再以冠层占比
            # 豁免——E 坡冠占 0.93 的面恰是「密冠草皮
            # 坡」本体，豁免等于规则自废。公园帧低带
            # 定存在（v6.44 口径）：信号不在即地面非
            # 灌木，绿只留信号斑块。无低带覆盖（cf
            # 为 None）仍跳过（无据不判）。
            if canopy_fraction(grid, r["poly"]) is None:
                continue
            pen = grid.poly_to_en(r["poly"])
            if not pen.intersects(u):
                removed.append(r["poly"])
                stats["removed_m2"] += r["poly"].area
                del records[ri - 1]
                ri -= 1
                stats["dropped"] += 1
                continue
            rest = pen.intersection(u)
            parts = [grid.poly_to_xy(p)
                     for p in LowBandGrid._polygonal_parts(rest)
                     if p.area >= min_part]
            if not parts:
                removed.append(r["poly"])
                stats["removed_m2"] += r["poly"].area
                del records[ri - 1]
                ri -= 1
                stats["dropped"] += 1
                continue
            kept = _uu(parts)
            if kept.area >= 0.85 * r["poly"].area:
                continue
            removed.append(
                r["poly"].difference(kept))
            stats["removed_m2"] += \
                r["poly"].area - kept.area
            subs = []
            for p in parts:
                nr = dict(r)
                nr["poly"] = _smooth_poly(p)
                nr["evidence"] = (r.get("evidence") or "") + \
                    "；树/草地面层（修复批5）：开阔冠层下" \
                    "绿面只留本级信号斑块、余部露草皮底"
                subs.append(nr)
            records[ri - 1:ri] = subs
            ri += len(subs) - 1
            stats["shrunk"] += 1
        except Exception:
            continue
    return stats, removed


def candidate_items(candidates, proj):
    """410 候选 → 实勘清单预建项（口径同 build_survey_items 项）。"""
    items = []
    for c in candidates:
        cen = c["poly"].centroid
        lat, lon = proj.inverse(cen.x, cen.y)
        cal = ("class 3 份额" if c["caliber"] == "c3"
               else "高度带份额")
        items.append({
            "type": "410 候选（点云低带）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "候选 410（未定级）",
            "area_m2": int(round(c["area"])),
            "confidence": "medium" if c["high_conf"] else "low",
            "priority": "高" if c["high_conf"] else "中",
            "evidence": (f"点云低带检出：9 m 格{cal}峰值 "
                         f"{c['max_share']:.3f}、均值 "
                         f"{c['mean_share']:.3f}（门限 0.06"
                         f"{'、高置信 0.10 命中' if c['high_conf'] else ''}"
                         "）；所在林分现定级 "
                         f"{c['stand_kind']}"
                         "（v1.6 体系：候选只立项、不自动定级）"),
            "reason": ("410 须有正面证据才许定级：请实勘确认该片"
                       "身体带（0.3–2 m）是否真被灌木/密生幼树"
                       "填满（<20% 速度）；确认后在编辑器改判 "
                       "410，否决后回填实际等级"),
            "predicted": "410（点云低带候选）",
            "predict_basis": f"lb_share 检出（{cal}），City 2022 "
                             "复跑定值门限",
        })
    return items


# ------------------------------------------------------------------
# 双诊断图（体系第六节的标准交付形态）
# ------------------------------------------------------------------

def write_diag_maps(base, grid, records, candidates, decl_deg):
    """写 {base}-diag-canopy.png 与 {base}-diag-passability.png。

    诊断图用真北 (e, n) 坐标（与主图的磁北向上相差 decl_deg，
    图内注明）。返回写出的路径列表。
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MplPoly
    from matplotlib.collections import PatchCollection

    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC",
                                       "WenQuanYi Micro Hei",
                                       "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    paths = []
    g = grid.g_half
    extent = [-g, g, -g, g]

    # ---- 图一：实际冠层覆盖（点云实测）----
    if grid.maxh3 is not None:
        mh = np.where(grid.maxh3 > -900, grid.maxh3, np.nan)
        k = 3                                # 3×3 个 3 m 格 → 9 m
        h3, w3 = mh.shape
        hh, ww = (h3 // k) * k, (w3 // k) * k
        blk = mh[:hh, :ww].reshape(hh // k, k, ww // k, k)
        cpc = np.nanmean((blk > 2.5).astype(float), axis=(1, 3))
        d = grid.d_half
        fig, ax = plt.subplots(figsize=(8.2, 7.6))
        im = ax.imshow(cpc, extent=[-d, d, -d, d], origin="upper",
                       cmap="YlGn", vmin=0, vmax=1)
        ax.set_title("诊断图一 · 实际冠层覆盖（点云实测，9 m 格，"
                     "真北向上）")
        ax.set_xlabel("东 (m)")
        ax.set_ylabel("北 (m)")
        fig.colorbar(im, ax=ax, shrink=0.85, label="冠层覆盖率")
        fig.tight_layout()
        p1 = f"{base}-diag-canopy.png"
        fig.savefig(p1, dpi=170)
        plt.close(fig)
        paths.append(p1)

    # ---- 图二：预测通行性及置信度 ----
    from shapely.geometry import MultiPolygon
    grade_col = {405: "#ffffff", 406: "#CDFABE", 407: "#CDFABE",
                 408: "#60CD40", 409: "#60CD40", 410: "#12AA22"}
    fig, ax = plt.subplots(figsize=(8.2, 7.6))
    ax.set_facecolor("#f4f1e8")

    def _draw(recs, alpha):
        polys, cols = [], []
        for r in recs:
            gr = _RUNG.get(r["kind"])
            if gr is None:
                continue
            pe = grid.poly_to_en(r["poly"])
            parts = (list(pe.geoms) if isinstance(pe, MultiPolygon)
                     else [pe])
            for p in parts:
                polys.append(MplPoly(np.asarray(p.exterior.coords),
                                     closed=True))
                cols.append(grade_col.get(gr, "#dddddd"))
        if polys:
            pc = PatchCollection(polys, facecolors=cols,
                                 edgecolors="#888888", linewidths=0.3,
                                 alpha=alpha)
            ax.add_collection(pc)

    _draw([r for r in records if r.get("lb_status") == "ok"], 1.0)
    _draw([r for r in records if r.get("lb_status") != "ok"], 0.4)
    for c in candidates:
        pe = grid.poly_to_en(c["poly"])
        parts = (list(pe.geoms) if isinstance(pe, MultiPolygon)
                 else [pe])
        for p in parts:
            ax.add_patch(MplPoly(
                np.asarray(p.exterior.coords), closed=True,
                fill=False, edgecolor="#d400aa", linewidth=1.6))
    ax.set_xlim(-g, g)
    ax.set_ylim(-g, g)
    ax.set_aspect("equal")
    ax.set_title("诊断图二 · 预测通行性及置信度\n"
                 "（全色 = 低带已验，淡色 = 无低带覆盖；品红圈 = "
                 f"410 候选；真北向上，与主图相差 {decl_deg:+.1f}°）",
                 fontsize=10)
    ax.set_xlabel("东 (m)")
    ax.set_ylabel("北 (m)")
    handles = [MplPoly([[0, 0]], facecolor=grade_col[g],
                       edgecolor="#888888", label=f"{g}")
               for g in (405, 406, 408, 410)]
    ax.legend(handles=handles, loc="lower left", fontsize=8,
              title="预测等级", title_fontsize=8)
    fig.tight_layout()
    p2 = f"{base}-diag-passability.png"
    fig.savefig(p2, dpi=170)
    plt.close(fig)
    paths.append(p2)
    return paths


# ------------------------------------------------------------------
# 放松判级：露头推断未知（Lijian 2026-12-20「那就放松了判」）
# ------------------------------------------------------------------
# 病灶：forest_unknown（OSM 林地、无 density 标注）与
# green_ground（正射植被地面、无速度证据）从未进入低带裁决
# 通道——低带格 100% 覆盖、证据就在输入端，终局却整面转
# veg_pending 浅蓝（QE 实测 82,747 + 16,538 m²）。这是处理中
# 丢失，不是没数据。
#
# 放松口径（通用机制，不按地点分叉）：
# 1. 覆盖门 COVER_MIN 0.80 → 0.15：面内露头（有点格）采样
#    够判即可，遮蔽部按同面露头份额推断（举一反三）；
# 2. 地面回波门 GND_GATE 不再否决：地面回波稀本身是林下
#    遮蔽信号，只记录不拒绝；
# 3. 分布定级不再要求决定性主导/未定对立项：27 m 块逐块
#    分区（405/406/408 区），面按块区切分落级，余部归主导
#    区；小面走聚合阶梯，阶梯结果直接落级不倾斜；
# 4. 无采样面借邻面推断：27 m 邻域内已判级面面积主导级，
#    再无则同类已判面全图主导级（同类泛化）；
# 5. 封顶 408：410 仍须正面证据/实勘，不自动定级；
# 6. green_ground 身份下限 406：正射已认植被地面（非草坪），
#    低份额只说明灌木稀疏，不洗白成 405/401。
# 仍无任何推断依据者保留原 kind，终局照旧转待勘并公告。

RELAX_COVER_MIN = 0.15
_RELAX_KIND = {
    "forest_unknown": {0: "forest", 1: "veg_slow", 2: "veg_walk"},
    "green_ground": {0: "veg_slow", 1: "veg_slow", 2: "veg_walk"},
}
_GRADE_OF_KIND = {"forest": 405, "forest_provisional": 405, "veg_slow": 406, "veg_walk": 408}


_KIND_CENTER = {"forest": 0.85, "forest_provisional": 0.85, "veg_pending": 0.85, "veg_slow": 0.65,
                "under_slow": 0.65, "veg_walk": 0.40,
                "under_fight": 0.40, "veg_fight": 0.10}
# 速度比 -> 序数分：文献阈值 0.70/0.60/0.20 恰落在相邻
# kind 中心中点（0.75/0.525/0.25），等值线落界与块判级
# 同口径，不另设阈值。
_SPEED_ANCHOR = ((0.0, 0.05), (0.20, 0.25), (0.60, 0.525),
                 (0.70, 0.75), (1.0, 0.95))


def _speed_to_score(speed):
    xs = [a for a, _b in _SPEED_ANCHOR]
    ys = [b for _a, b in _SPEED_ANCHOR]
    return float(np.interp(float(speed), xs, ys))


# 棋盘格圆法模式（2026-12-20 合并轮，待 Lijian 裁决）：
# guarded=原守卫回退（现状）；corner=A 小σ圆角（守卫回退时
# 降 σ 只切角、保逐等级面积，Chaikin 兜底）；redistribute=
# B 面积再分配（守卫回退时放宽逐等级漂移、连续场溶解棋盘
# 格，代价是中间等级系统性增面积）。CLI --veg-smooth-mode
# 切换，默认 guarded 不改现状行为。
VEG_SMOOTH_MODE = "guarded"
# B 模式再分配预算（有界，非无界放行）：换级面积（逐 kind
# 正漂移之和）≤ 连通域面积 35%；逐 kind 绝对漂移 ≤ 域面积
# 35%；原 ≥150 m² 的 kind 不得被溶解到 <10%（不消灭等级）；
# 外边界漂移仍 ≤10%（身份外界不随等级再分配漂移）。依据：
# 合成等量三等级 27 m 棋盘格 σ=8 场平滑的机制固有再分配
# 为域面积 32%、中间级 +96%（场平均向中间档收敛）；预算
# 35% 恰容纳该固有量级、拒绝更大失控，超预算降 σ 重试。
REDISTRIBUTE_BUDGET = 0.35


def _chaikin_partition(pieces, face_poly, dom_kind, kinds):
    """A 模式兜底：逐面加密 5 m 段 + Chaikin 两轮只切角，
    再按 dom 优先互斥重组（重叠切除、缝隙归 dom），不改
    等级归属域。返回 (new_pieces, outer_area) 或 None。"""
    from shapely.geometry import Polygon as _Pg_ck
    from shapely.ops import unary_union as _uu_ck
    smoothed = {}
    for k in kinds:
        parts = []
        for kk, g in pieces:
            if kk != k:
                continue
            for q in LowBandGrid._polygonal_parts(g):
                try:
                    q2 = q.segmentize(5.0)
                    for _rnd in range(2):
                        q2 = _Pg_ck(
                            _chaikin_ring(
                                list(q2.exterior.coords)),
                            [_chaikin_ring(list(r.coords))
                             for r in q2.interiors])
                    if not q2.is_valid:
                        q2 = q2.buffer(0)
                    parts.append(q2 if not q2.is_empty else q)
                except Exception:
                    parts.append(q)
        if parts:
            smoothed[k] = _uu_ck(parts)
    if not smoothed:
        return None
    outer_u = _uu_ck(list(smoothed.values()))
    order = [dom_kind] + [k for k in kinds if k != dom_kind]
    claimed = None
    final = {}
    for k in order:
        g = smoothed.get(k)
        if g is None or g.is_empty:
            continue
        if claimed is not None:
            try:
                g = g.difference(claimed)
            except Exception:
                pass
        if g is None or g.is_empty:
            continue
        final[k] = g
        claimed = g if claimed is None else _uu_ck([claimed, g])
    if claimed is None:
        return None
    try:
        gap = outer_u.difference(claimed)
    except Exception:
        gap = None
    if gap is not None and not gap.is_empty and gap.area > 0.5:
        final[dom_kind] = _uu_ck(
            [final.get(dom_kind, gap), gap]) \
            if dom_kind in final else gap
        claimed = _uu_ck([claimed, gap])
    new_pieces = []
    for k in kinds:
        g = final.get(k)
        if g is None:
            continue
        for q in LowBandGrid._polygonal_parts(g):
            if q.area >= 1.0:
                new_pieces.append((k, q))
    if not new_pieces:
        return None
    return new_pieces, float(claimed.area)


def _smooth_block_partition(pieces, face_poly, dom_kind,
                            sigma_m=8.0, scores=None,
                            mode=None):
    """植被分区界线圆滑化（2026-12-20 Lijian「不够圆滑，
    菱角太分明」）。

    病灶：推断落级在终局平滑之后才跑，旧平滑只处理多块
    面的内界（sigma=4.5 m 投票）、外边界原样保留身份面
    的直边尖角，单块/整面落级者更是一点没平滑——图上
    白/绿面呈多边形菱角，与成图手绘曲线不符。

    做法（通用机制）：1 m 格上建连续场再取等值线落界。
    内界：每块以其文献速度比（scores 与 pieces 同序；
    缺省用 kind 中心分）填场，高斯平滑（sigma=8 m，约
    块边长 1/3）后按相邻 kind 中心中点分档——界线随
    沿界速度变化弯曲，不再是 27 m 直段拼角。外界：面
    掩膜同场高斯投票，0.5 等值线为新外边界，凸/凹角
    同步圆角（半径 ~sigma）。矢量化后抽稀 1.4 m + Chaikin
    两轮去格阶梯，分区内互斥重组（重叠按 dom 优先、
    缝隙归 dom），不留黄缝。
    守卫：新外界面面积漂移 >10% 或逐 kind（≥150 m²）
    漂移 >35% 时降 sigma 重试。
    棋盘格回退处置按 mode（见 VEG_SMOOTH_MODE 注释）：
    guarded 回退原 pieces；corner 降 σ（3.2/2.4/1.8 m）
    只切角、同守卫，再不过 Chaikin 切角兜底；redistribute
    以再分配预算守卫（REDISTRIBUTE_BUDGET）重试 σ
    8/6.4/5.1 m 溶解棋盘格。小面 sigma 按 sqrt(面积)
    收缩，防小面被抹掉。返回 (new_pieces, info)，info
    含 path/sigma/逐 kind 漂移记账，不静默改图。
    """
    from shapely.ops import unary_union as _uu_sm

    mode = mode or VEG_SMOOTH_MODE or "guarded"
    kinds = sorted({k for k, _g in pieces},
                   key=lambda k: -_KIND_CENTER.get(k, 0.5))
    if face_poly is None or face_poly.is_empty \
            or face_poly.area < 25.0:
        return pieces, None
    if scores is None:
        scores = [_KIND_CENTER.get(k, 0.5) for k, _g in pieces]
    centers = [_KIND_CENTER.get(k, 0.5) for k in kinds]
    cuts = [(centers[i] + centers[i + 1]) / 2.0
            for i in range(len(kinds) - 1)]
    a_old = {k: sum(g.area for kk, g in pieces if kk == k)
             for k in kinds}

    def _internal_boundary(ps):
        tot = 0.0
        for k in kinds:
            u = _uu_sm([g for kk, g in ps if kk == k])
            tot += u.length
        return max(0.0, (tot - face_poly.length) / 2.0)

    def _drift(new_pieces):
        return {k: sum(g.area for kk, g in new_pieces
                       if kk == k) - a_old[k] for k in kinds}

    def _guarded_ok(new_pieces, outer_area):
        if abs(outer_area - face_poly.area) \
                > 0.10 * face_poly.area:
            return False
        d = _drift(new_pieces)
        return all(abs(d[k]) <= 0.35 * a_old[k]
                   for k in kinds if a_old[k] >= 150.0)

    def _redistribute_ok(new_pieces, outer_area):
        if abs(outer_area - face_poly.area) \
                > 0.10 * face_poly.area:
            return False
        d = _drift(new_pieces)
        budget = REDISTRIBUTE_BUDGET * face_poly.area
        if sum(max(0.0, v) for v in d.values()) > budget:
            return False
        for k in kinds:
            if abs(d[k]) > budget:
                return False
            if a_old[k] >= 150.0 and \
                    a_old[k] + d[k] < 0.10 * a_old[k]:
                return False
        return True

    def _accept(new_pieces, outer_area, sigma_try, path):
        d = _drift(new_pieces)
        info = {
            "boundary_before_m": round(
                _internal_boundary(pieces), 1),
            "boundary_after_m": round(
                _internal_boundary(new_pieces), 1),
            "sigma_m": round(sigma_try, 2),
            "outer_area_drift": round(
                outer_area / face_poly.area - 1.0, 4),
            "mode": mode,
            "path": path,
            "kind_drift_m2": {k: round(v, 1)
                              for k, v in d.items()},
            "redistributed_m2": round(
                sum(max(0.0, v) for v in d.values()), 1),
        }
        return new_pieces, info

    def _try_field(sigma_try, ok_fn, path):
        try:
            got = _smooth_partition_once(
                pieces, scores, face_poly, dom_kind,
                kinds, cuts, sigma_try)
        except Exception:
            got = None
        if got is None:
            return None
        new_pieces, outer_area = got
        if not ok_fn(new_pieces, outer_area):
            return None
        return _accept(new_pieces, outer_area, sigma_try, path)

    sigma_eff = min(float(sigma_m),
                    max(2.5, 0.18 * math.sqrt(face_poly.area)))
    for sigma_try in (sigma_eff, sigma_eff * 0.6):
        got = _try_field(sigma_try, _guarded_ok, "field")
        if got is not None:
            return got
    # ---- 守卫回退处置：棋盘格两种圆法 ----
    if mode == "corner":
        for sigma_try in (3.2, 2.4, 1.8):
            if sigma_try >= sigma_eff * 0.6:
                continue
            got = _try_field(sigma_try, _guarded_ok,
                             "corner_field")
            if got is not None:
                return got
        try:
            got = _chaikin_partition(pieces, face_poly,
                                     dom_kind, kinds)
        except Exception:
            got = None
        if got is not None:
            new_pieces, outer_area = got
            if _guarded_ok(new_pieces, outer_area):
                return _accept(new_pieces, outer_area, 0.0,
                               "corner_chaikin")
    elif mode == "redistribute":
        for sigma_try in (sigma_eff, sigma_eff * 0.8,
                          sigma_eff * 0.64):
            got = _try_field(sigma_try, _redistribute_ok,
                             "redistribute_field")
            if got is not None:
                return got
    return pieces, None


def _smooth_partition_once(pieces, scores, face_poly,
                           dom_kind, kinds, cuts, sigma_m):
    """单次场平滑：返回 (new_pieces, 外界面面积) 或 None。"""
    from scipy import ndimage as _ndi_sm
    from shapely.geometry import MultiPolygon as _MP_sm
    from shapely.geometry import Polygon as _Pg_sm
    from shapely.ops import unary_union as _uu_sm

    margin = int(math.ceil(2.0 * sigma_m)) + 2
    minx, miny, maxx, maxy = face_poly.bounds
    minx -= margin
    miny -= margin
    maxx += margin
    maxy += margin
    w = int(math.ceil(maxx - minx)) + 1
    h = int(math.ceil(maxy - miny)) + 1
    if w < 8 or h < 8 or w * h > 4_000_000:
        return None
    from matplotlib.path import Path as _MplPath_sm
    _gx = minx + np.arange(w) + 0.5
    _gy = maxy - np.arange(h) - 0.5
    _XX, _YY = np.meshgrid(_gx, _gy)
    _pts = np.stack([_XX.ravel(), _YY.ravel()], 1)

    def _raster(geom):
        m = np.zeros((h, w), bool)
        parts = (list(geom.geoms)
                 if isinstance(geom, _MP_sm) else [geom])
        for p in parts:
            if not isinstance(p, _Pg_sm) or p.is_empty:
                continue
            inside = _MplPath_sm(
                np.asarray(p.exterior.coords)
            ).contains_points(_pts).reshape(h, w)
            for ring in p.interiors:
                inside &= ~_MplPath_sm(
                    np.asarray(ring.coords)
                ).contains_points(_pts).reshape(h, w)
            m |= inside
        return m

    face_m = _raster(face_poly)
    if not face_m.any():
        return None
    # 连续分场：块分填面内，归一化卷积平滑（面外外推）
    score_m = np.zeros((h, w), np.float32)
    for (_k, g), s in zip(pieces, scores):
        score_m[_raster(g)] = float(s)
    # pieces 未覆盖的面内余部（理论上已归 dom）填 dom 中心
    rest = face_m & (score_m == 0)
    if rest.any():
        score_m[rest] = _KIND_CENTER.get(dom_kind, 0.5)
    wgt = _ndi_sm.gaussian_filter(
        face_m.astype(np.float32), sigma_m, mode="nearest")
    field = _ndi_sm.gaussian_filter(
        score_m * face_m, sigma_m, mode="nearest") \
        / np.maximum(wgt, 1e-6)
    # 阈值 <0.5 补偿 Chaikin 切角的系统性缩面；小面/
    # 窄面周长面积比大、缩面占比高，阈值随之再降，
    # 否则面积守卫把小面整批回退、菱角原样落图。
    _pa = face_poly.length / max(face_poly.area, 1.0)
    _thr = max(0.36, 0.475 - 0.25 * max(0.0, _pa - 0.05))
    outer_m = wgt >= _thr
    if not outer_m.any():
        return None
    # 分档：cuts 降序，label 0..len(kinds)-1
    lab = np.zeros((h, w), np.int32)
    for c in cuts:
        lab += (field < c)
    lab_in = np.where(outer_m, lab + 1, 0).astype(np.int32)
    from rasterio.features import shapes as _rshapes
    from rasterio.transform import Affine as _Affine
    from shapely.geometry import shape as _shp_shape

    tr = _Affine(1.0, 0.0, minx, 0.0, -1.0, maxy)
    by_kind = {k: [] for k in kinds}
    for geom_d, val in _rshapes(lab_in, mask=outer_m,
                                transform=tr):
        by_kind[kinds[int(val) - 1]].append(_shp_shape(geom_d))
    # 矢量圆滑：抽稀去格阶梯 + Chaikin 一轮
    smoothed = {}
    for k in kinds:
        if not by_kind[k]:
            continue
        u = _uu_sm(by_kind[k]).simplify(
            min(1.4, max(0.4, math.sqrt(face_poly.area) / 15.0)),
            preserve_topology=True)
        parts = []
        for q in LowBandGrid._polygonal_parts(u):
            try:
                # 先加密到 4 m 段再 Chaikin：长直边不加密
                # 时切角量随边长放大（54 m 方块两轮缩面
                # 16%，守卫整组回退、棋盘格菱角原样落图）
                q2 = q.segmentize(4.0)
                for _rnd in range(2):
                    q2 = _Pg_sm(
                        _chaikin_ring(
                            list(q2.exterior.coords)),
                        [_chaikin_ring(list(r.coords))
                         for r in q2.interiors])
                if not q2.is_valid:
                    q2 = q2.buffer(0)
                parts.append(q2 if not q2.is_empty else q)
            except Exception:
                parts.append(q)
        if parts:
            smoothed[k] = _uu_sm(parts)
    if not smoothed:
        return None
    outer_u = _uu_sm(list(smoothed.values()))
    # 互斥重组：dom 先 claim，其余依次切除重叠；缝隙归 dom
    order = [dom_kind] + [k for k in kinds if k != dom_kind]
    claimed = None
    final = {}
    for k in order:
        g = smoothed.get(k)
        if g is None or g.is_empty:
            continue
        if claimed is not None:
            try:
                g = g.difference(claimed)
            except Exception:
                pass
        if g is None or g.is_empty:
            continue
        final[k] = g
        claimed = g if claimed is None else _uu_sm(
            [claimed, g])
    if claimed is None:
        return None
    try:
        gap = outer_u.difference(claimed)
    except Exception:
        gap = None
    if gap is not None and not gap.is_empty and gap.area > 0.5:
        final[dom_kind] = _uu_sm(
            [final.get(dom_kind, gap), gap]) \
            if dom_kind in final else gap
        claimed = _uu_sm([claimed, gap])
    new_pieces = []
    for k in kinds:
        g = final.get(k)
        if g is None:
            continue
        for q in LowBandGrid._polygonal_parts(g):
            if q.area >= 1.0:
                new_pieces.append((k, q))
    if not new_pieces:
        return None
    return new_pieces, float(claimed.area)





_VEG_PART_KINDS = ("forest", "veg_slow", "veg_walk",
                   "veg_fight", "under_slow", "under_fight")


def smooth_veg_partition(areas, canopy_draw):
    """终局植被分区圆滑化（2026-12-20 Lijian「不够圆滑，
    菱角太分明」补完）。

    推断落级面已在 infer_exposed_grades 内圆滑，但图上
    仍有大片棋盘格直边——那是更早判级链产出的植被面
    （冠层/块判级），不在推断通道内，终局平滑又排在
    判级链之前被后续切分重新棱角化。此处在终局互斥
    差分之前，把 areas+canopy_draw 全部植被等级面按
    连通域成组，逐组走 _smooth_block_partition 场平滑
    （内界等值线弯曲、外边界圆角、分区互斥守恒），
    产出统一回 areas（绘制层序由终局差分固定，不靠
    列表位置）。非植被面原样保留；组守卫不过整组回退
    原面。返回 (areas, canopy_draw, stats)。
    """
    from shapely.ops import unary_union as _uu_vp

    stats = {"components": 0, "components_smoothed": 0,
             "faces_in": 0, "area_in_m2": 0.0,
             "mode": VEG_SMOOTH_MODE,
             "components_by_path": {},
             "components_fallback": 0,
             "kind_drift_m2": {},
             "redistributed_m2": 0.0,
             # 410 不扩张守卫（2026-12-23 双链守卫）：
             # 文献门封顶 408 的面与真 408 在 areas 里
             # 无标记可分，平滑场再分配（漂移预算 35%）
             # 可把相邻 veg_fight 扩张进封顶区＝变相
             # 升 410。通用规则：平滑不得使 veg_fight
             # 面积增长（>1 m² 栅格容差），违者整组
             # 回退原面并记账——410 面积只能由正面
             # 证据工序产生，不能由界线圆滑产生。
             "veg_fight_growth_blocked_components": 0,
             "veg_fight_growth_blocked_m2": 0.0}
    veg = []
    keep_a, keep_c = [], []
    for k, p in areas or ():
        if k in _VEG_PART_KINDS and p is not None \
                and not p.is_empty:
            veg.append((k, p))
        else:
            keep_a.append((k, p))
    for k, p in canopy_draw or ():
        if k in _VEG_PART_KINDS and p is not None \
                and not p.is_empty:
            veg.append((k, p))
        else:
            keep_c.append((k, p))
    if not veg:
        return areas, canopy_draw, stats
    stats["faces_in"] = len(veg)
    stats["area_in_m2"] = round(sum(p.area for _k, p in veg), 1)
    try:
        # 终局面可能带无效环（切分残留），先修复再并集，
        # 否则 unary_union 抛错整项跳过（QE 实测 692 面
        # 0 连通域即此病，静默不平滑）。
        from shapely import make_valid as _mv_vp
        veg = [(k, _mv_vp(p) if not p.is_valid else p)
               for k, p in veg]
        veg = [(k, p) for k, p in veg
               if p is not None and not p.is_empty]
        union = _uu_vp([p for _k, p in veg])
    except Exception as _e_vp:
        stats["error"] = repr(_e_vp)
        return areas, canopy_draw, stats
    comps = [c for c in LowBandGrid._polygonal_parts(union)
             if c.area >= 25.0]
    # 碎面（<25 m² 连通域）原样保留，不参与场平滑
    small = [c for c in LowBandGrid._polygonal_parts(union)
             if c.area < 25.0]
    out_veg = []
    if small:
        small_u = _uu_vp(small)
        for k, p in veg:
            try:
                inter = p.intersection(small_u)
            except Exception:
                continue
            for q in LowBandGrid._polygonal_parts(inter):
                if q.area >= 1.0:
                    out_veg.append((k, q))
    for comp in comps:
        stats["components"] += 1
        pieces = []
        for k, p in veg:
            if not p.intersects(comp):
                continue
            try:
                inter = p.intersection(comp)
            except Exception:
                continue
            for q in LowBandGrid._polygonal_parts(inter):
                if q.area >= 1.0:
                    pieces.append((k, q))
        if not pieces:
            continue
        acc = {}
        for k, q in pieces:
            acc[k] = acc.get(k, 0.0) + q.area
        dom = max(acc, key=lambda kk: acc[kk])
        new_pieces, info = _smooth_block_partition(
            pieces, comp, dom)
        if info is not None:
            _fight_old = sum(q.area for k, q in pieces
                             if k == "veg_fight")
            _fight_new = sum(q.area for k, q in new_pieces
                             if k == "veg_fight")
            if _fight_new > _fight_old + max(
                    1.0, 0.001 * _fight_old):
                stats["veg_fight_growth_blocked_components"] += 1
                stats["veg_fight_growth_blocked_m2"] = round(
                    stats["veg_fight_growth_blocked_m2"]
                    + (_fight_new - _fight_old), 1)
                info = None
        if info is None:
            stats["components_fallback"] += 1
            out_veg.extend(pieces)
        else:
            stats["components_smoothed"] += 1
            _path = info.get("path", "field")
            stats["components_by_path"][_path] = \
                stats["components_by_path"].get(_path, 0) + 1
            for _k, _v in (info.get("kind_drift_m2")
                           or {}).items():
                stats["kind_drift_m2"][_k] = round(
                    stats["kind_drift_m2"].get(_k, 0.0) + _v, 1)
            stats["redistributed_m2"] = round(
                stats["redistributed_m2"]
                + info.get("redistributed_m2", 0.0), 1)
            out_veg.extend(new_pieces)
    return keep_a + out_veg, keep_c, stats


def infer_exposed_grades(areas, grid, frame_poly=None):
    """forest_unknown / green_ground 面经文献引擎判级门落级。

    2026-12-20 接入：判级不再用低带份额单变量阶梯，改走
    literature_gate（合并文献引擎连续速度比 + 能见度双条件，
    系数冻结、visibility unknown 保守变体、reject 分层记账
    不转浅蓝，见 literature_gate 模块头）。27 m 块逐块分区，
    小面整面一 cell；无采样面邻面/同类主导回退保留；
    green_ground 身份下限 406、封顶 408 保留。

    返回 (new_areas, stats, inferred_polys)。非目标 kind 原样
    保留；目标面切分后总面积守恒（余部归主导级，不静默
    丢失）。inferred_polys 只含真绿落级面；速度 405 产
    forest_provisional（浅蓝、provisional 账），不作确认证据。
    """
    from shapely.ops import unary_union as _uu_relax

    import literature_gate as _lit

    stats = {"faces_in": 0, "faces_graded": 0, "faces_neighbor": 0,
             "faces_kind_dominant": 0, "faces_kept_pending": 0,
             "area_in_m2": 0.0, "area_graded_m2": 0.0,
             "by_grade_m2": {}, "by_source_m2": {},
             "area_direct_m2": 0.0, "area_neighbor_m2": 0.0,
             "area_provisional405_m2": 0.0, "area_pending_m2": 0.0,
             "area_kind_dominant_m2": 0.0,
             "cover_min": RELAX_COVER_MIN,
             "rule": ("literature gate: merged engine continuous "
                      "speed ratio (density/slope/veg-roughness, "
                      "frozen coefficients) + visibility unknown "
                      "conservative variant; 27m blocks, cap 408, "
                      "reject layered not pale-blue, neighbour/"
                      "kind dominant fallback")}
    out = []
    pending_idx = []          # (out_index, source_kind, poly)
    inferred_polys = []
    graded_by_source = {}     # source -> {kind: area}
    _grade_of = dict(_GRADE_OF_KIND)
    _grade_of.update({"under_slow": 407, "under_fight": 409})

    def _book(src, kind, area):
        if kind == "forest_provisional":
            stats["by_grade_m2"]["405_provisional"] = \
                stats["by_grade_m2"].get("405_provisional", 0.0) + area
            stats["area_provisional405_m2"] += area
        elif kind == "veg_pending":
            stats["by_grade_m2"]["pending"] = \
                stats["by_grade_m2"].get("pending", 0.0) + area
            stats["area_pending_m2"] += area
        else:
            stats["by_grade_m2"][str(_grade_of[kind])] = \
                stats["by_grade_m2"].get(str(_grade_of[kind]),
                                         0.0) + area
            stats["area_graded_m2"] += area
        stats["by_source_m2"][src] = \
            stats["by_source_m2"].get(src, 0.0) + area
        graded_by_source.setdefault(src, {})
        graded_by_source[src][kind] = \
            graded_by_source[src].get(kind, 0.0) + area

    def _frame_area(p):
        if frame_poly is None:
            return float(p.area)
        try:
            return float(p.intersection(frame_poly).area)
        except Exception:
            return float(p.area)

    # ---- 第一遍：收集目标面与判级 cell（块/整面）----
    # face_rec: (out_pos_placeholder, src, poly, units)
    # unit: (cell_or_None, geom_xy)  geom 为该块切分几何
    face_recs = []
    all_cells = []
    for k, p in areas or ():
        if k not in _RELAX_KIND or p is None or p.is_empty:
            out.append((k, p))
            continue
        fa = _frame_area(p)
        if fa <= 0:
            out.append((k, p))
            continue
        stats["faces_in"] += 1
        stats["area_in_m2"] += fa
        units = []
        try:
            poly_en = grid.poly_to_en(p)
            feats = grid.unit_feats(poly_en)
        except Exception:
            poly_en, feats = None, None
        if feats is not None and feats.get("coverage", 0) \
                >= RELAX_COVER_MIN and feats.get("cells", 0) >= 25:
            blocks = None
            try:
                blocks = _stand_blocks(grid, poly_en)
            except Exception:
                blocks = None
            if blocks is not None and len(blocks[1]) >= 2 \
                    and p.area >= 700.0:
                _zones, vals, org, bk, e0n1 = blocks
                for a, b, _s, _t, _z in vals:
                    sub_en = _blocks_poly({(a, b)}, org, bk,
                                          e0n1, poly_en)
                    if sub_en is None or sub_en.is_empty:
                        continue
                    sub = grid.poly_to_xy(sub_en)
                    try:
                        sub = sub.intersection(p)
                    except Exception:
                        continue
                    if sub is None or sub.is_empty:
                        continue
                    cell = None
                    try:
                        cell = _lit.aggregate_cell(
                            grid, sub_en,
                            f"f{len(face_recs)}b{a}_{b}",
                            _frame_area(sub))
                    except Exception:
                        cell = None
                    if cell is not None and \
                            cell["_coverage"] < RELAX_COVER_MIN:
                        cell = None
                    units.append((cell, sub))
                    if cell is not None:
                        all_cells.append(cell)
            if not units:
                # 小面/块不足：整面一 cell
                cell = None
                try:
                    cell = _lit.aggregate_cell(
                        grid, poly_en, f"f{len(face_recs)}whole",
                        fa)
                except Exception:
                    cell = None
                if cell is not None:
                    units.append((cell, p))
                    all_cells.append(cell)
        face_recs.append((len(out), k, p, units))
        out.append((k, p))          # 占位，第二遍替换/展开

    # ---- 文献引擎统一判级（AOA 参照域 fail-closed）----
    # AOA 参照域扩全帧冠层块（桌面证据挖潜 2026-12-22）；
    # 2026-12-23 评审阻断修复：参照生成失败/为空禁止
    # reference_cells=_ref_cells or None 静默回退候选
    # cells 自参照——旧代码一失败就换参照分布且账上
    # 无痕。现按 ORIMAP_AOA_REFERENCE=frame（默认，
    # 全帧 27 m 冠层块）|legacy（旧未知面子集参照，
    # 同输入 A/B）分流，开关与状态进 stats；frame
    # 参照无效时 grade_cells 返回 AOA_REFERENCE_INVALID
    # 全批 pending（见 literature_gate），本函数随之
    # 禁用邻面/同类主导借级（见下 pending 回退段）。
    # 27 m = BLOCK27 分布定级尺度（阶梯在此尺度定标）；
    # 200 m² 边缘块下限与 canopy>=0.2 冠层块过滤为
    # 2026-12-22 扩域时的工程过滤值，代码/报告无定标
    # 出处（2026-12-23 查无），如实登记待裁定，不冒充
    # 定标值。
    _aoa_mode_raw = os.environ.get("ORIMAP_AOA_REFERENCE")
    _aoa_mode = ((_aoa_mode_raw or "frame").strip().lower())
    _ref_cells = []
    _ref_error = None
    _ref_partial = 0
    # A+C 批次参照池过滤账（2026-12-24）：过滤前瓦片数、
    # 200㎡ 面积门后、canopy>=0.2 后逐级计数进 stats；
    # ORIMAP_DUMP_CELLS 设置时另落过滤前瓦片 dump
    # （<dump>.ref-tiles.json：面积门淘汰只记 bounds/area，
    # canopy 门淘汰记完整 cell），供 UBC 候选路由排查与
    # 200/0.2 扰动实验。计数/落盘不改变参照构成。
    _ref_tiles_total = 0
    _ref_tiles_area_pass = 0
    _ref_dump = os.environ.get("ORIMAP_DUMP_CELLS")
    _ref_discarded = []
    if _aoa_mode == "frame":
        if frame_poly is None:
            _ref_error = ("frame_poly 缺失，无法生成全帧"
                          "参照（禁止回退候选自参照）")
        else:
            try:
                from shapely.geometry import box as _box
                _fen = grid.poly_to_en(frame_poly)
                _minx, _miny, _maxx, _maxy = _fen.bounds
                _x = _minx
                while _x < _maxx:
                    _y = _miny
                    while _y < _maxy:
                        _tile = _box(_x, _y,
                                     _x + 27.0, _y + 27.0)
                        _tile = _tile.intersection(_fen)
                        if not _tile.is_empty:
                            _ref_tiles_total += 1
                        if not _tile.is_empty and \
                                _tile.area >= 200.0:
                            _ref_tiles_area_pass += 1
                            _c = _lit.aggregate_cell(
                                grid, _tile,
                                f"ref{len(_ref_cells)}",
                                _tile.area)
                            if _c is not None and \
                                    _c["canopy_occupancy"] >= 0.2:
                                _ref_cells.append(_c)
                            elif _ref_dump:
                                _ref_discarded.append({
                                    "stage": "canopy_lt_0.2"
                                    if _c is not None
                                    else "aggregate_none",
                                    "bounds": list(_tile.bounds),
                                    "area_m2": _tile.area,
                                    "cell": _c})
                        elif _ref_dump and not _tile.is_empty:
                            _ref_discarded.append({
                                "stage": "area_lt_200",
                                "bounds": list(_tile.bounds),
                                "area_m2": _tile.area,
                                "cell": None})
                        _y += 27.0
                    _x += 27.0
            except Exception as _ref_e:
                # 部分参照不凑数：整批作废、具名上报，
                # 候选 pending——半帧参照的分布偏差
                # 不可知，凑合用即静默换口径。
                _ref_partial = len(_ref_cells)
                _ref_cells = []
                _ref_error = (
                    f"{type(_ref_e).__name__}: {_ref_e}"
                    f"（已生成 {_ref_partial} 个参照 cell "
                    f"整批作废）")
    elif _aoa_mode != "legacy":
        _ref_error = (f"ORIMAP_AOA_REFERENCE="
                      f"{_aoa_mode_raw!r} 非法"
                      f"（只许 legacy|frame）")
    results, lit_stats = _lit.grade_cells(
        all_cells,
        reference_cells=(_ref_cells
                         if _aoa_mode == "frame" else None),
        reference_mode=_aoa_mode_raw,
        reference_error=_ref_error)
    lit_stats["reference_frame_cells"] = len(_ref_cells)
    lit_stats["reference_partial_discarded"] = _ref_partial
    lit_stats["reference_tile_m"] = 27.0
    lit_stats["reference_tile_min_area_m2"] = 200.0
    lit_stats["reference_canopy_min"] = 0.2
    lit_stats["reference_tiles_before_filter"] = \
        _ref_tiles_total
    lit_stats["reference_tiles_area_pass"] = \
        _ref_tiles_area_pass
    lit_stats["reference_tiles_canopy_pass"] = \
        len(_ref_cells)
    if _ref_dump and _aoa_mode == "frame":
        try:
            import json as _json2
            with open(_ref_dump + ".ref-tiles.json",
                      "w") as _f2:
                _f2.write(_json2.dumps(
                    {"tiles_before_filter":
                     _ref_tiles_total,
                     "tiles_area_pass":
                     _ref_tiles_area_pass,
                     "tiles_canopy_pass":
                     len(_ref_cells),
                     "discarded": _ref_discarded},
                    sort_keys=True, default=str))
            print(f"  AOA ref-tiles dump: "
                  f"{_ref_dump}.ref-tiles.json "
                  f"discarded={len(_ref_discarded)}")
        except Exception as _e2:
            print(f"  AOA ref-tiles dump FAILED: {_e2}")
    stats["literature_gate"] = lit_stats
    stats["aoa_reference_mode"] = \
        lit_stats.get("aoa_reference_mode")
    stats["aoa_reference_status"] = \
        lit_stats.get("aoa_reference_status")
    _aoa_invalid = (lit_stats.get("aoa_reference_status")
                    == "AOA_REFERENCE_INVALID")
    result_by_id = {c["id"]: r for c, r in zip(all_cells, results)}

    # ---- 第二遍：按判级切分落图 ----
    # out 占位展开会移位，先记每面产出再重组 out
    produced = {}               # out_pos -> [(kind, poly), ...]
    _capped_polys = []          # 文献门封顶 410->408 的几何
    # areas 元组无标记通道：封顶几何存 grid，供后续
    # apply_cliff_foot_floor_all 按重叠给记录打
    # lit_capped_410 标，密灌合成不得再升 410
    # （2026-12-23 双链守卫）。每次 infer 覆写，防
    # 同 grid 复用时旧标记残留。
    for pos, k, p, units in face_recs:
        graded_units = []
        for cell, geom in units:
            if cell is None:
                continue
            r = result_by_id.get(cell["id"])
            if r is None:
                continue
            kind = r["kind"]
            if k == "green_ground" and kind in ("forest", "forest_provisional"):
                # 身份下限 406：草坪身份已在落位前切出
                # green_ground 重叠部（2026-12-20），余部
                # 为非草坪植被地面，下限语义成立。
                kind = "veg_slow"
            # 速度分：文献速度比映射序数分供界线等值线
            # 落界；green_ground 下限 406 同步封分 <0.75，
            # 平滑不得把 406 洗回 405。
            _score = _speed_to_score(
                r.get("speed_ratio") or 0.0)
            if k == "green_ground":
                _score = min(_score, 0.74)
            graded_units.append((kind, geom, _score,
                                 bool(r.get("capped_410"))))
        if not graded_units:
            pending_idx.append((pos, k, p))
            continue
        # 主导级（面积加权）：碎块/余部归主导，不成独立色块
        acc = {}
        for kind, geom, _sc, _cap in graded_units:
            acc[kind] = acc.get(kind, 0.0) + _frame_area(geom)
        _green_acc = {kk: vv for kk, vv in acc.items()
                      if kk in ("veg_slow", "veg_walk")}
        dom_kind = (max(_green_acc, key=lambda kk: _green_acc[kk])
                    if _green_acc else max(acc, key=lambda kk: acc[kk]))
        pieces = []
        piece_scores = []
        for kind, geom, _sc, _cap in graded_units:
            kk = kind if (_frame_area(geom) >= 150.0
                          or kind in ("veg_pending", "forest_provisional")
                          or dom_kind in ("veg_pending", "forest_provisional")) else dom_kind
            pieces.append((kk, geom))
            if _cap and kk == "veg_walk":
                _capped_polys.append(geom)
            # 碎块并入 dom 时分亦归 dom 中心，防小块
            # 在场上拉出独立色斑
            piece_scores.append(
                _sc if kk == kind
                else _KIND_CENTER.get(dom_kind, 0.5))
        covered = _uu_relax([g for _kk, g in pieces])
        try:
            rest = p.difference(covered)
        except Exception:
            rest = None
        if rest is not None and not rest.is_empty \
                and rest.area > 1.0:
            # 未覆盖余部无证据：待勘，不归主导级（面积守恒+不换账）
            pieces.append(("veg_pending", rest))
            piece_scores.append(0.85)
        # 界线圆滑化（2026-12-20 Lijian「不够圆滑，菱角
        # 太分明」）：内界速度场等值线 + 外边界圆角，
        # 单块/整面落级同样处理（旧版只平多块内界，
        # 外边界尖角原样落图）。见 _smooth_block_partition。
        if any(kk in ("veg_pending", "forest_provisional")
               for kk, _g in pieces):
            _sm_info = None  # 待勘/provisional 不进速度场平滑，防洗级
        else:
            pieces, _sm_info = _smooth_block_partition(
                pieces, p, dom_kind, scores=piece_scores)
        if _sm_info is not None:
            _sm = stats.setdefault("block_boundary_smoothing", {
                "faces": 0, "boundary_before_m": 0.0,
                "boundary_after_m": 0.0, "sigma_m": 8.0})
            _sm["faces"] += 1
            _sm["boundary_before_m"] += \
                _sm_info["boundary_before_m"]
            _sm["boundary_after_m"] += \
                _sm_info["boundary_after_m"]
        face_out = []
        for nk, g in pieces:
            try:
                g = g.intersection(p)
            except Exception:
                pass
            for q in LowBandGrid._polygonal_parts(g):
                if q.area < 1.0:
                    continue
                face_out.append((nk, q))
                if nk in ("veg_slow", "veg_walk"):
                    inferred_polys.append(q)
                _book(k, nk, _frame_area(q))
                stats["area_direct_m2"] += _frame_area(q)
        if face_out:
            stats["faces_graded"] += 1
            produced[pos] = face_out
        else:
            pending_idx.append((pos, k, p))

    # 重组 out：占位面以产出替换，未产出保留原面（待回退）
    new_out = []
    pos_map = {}
    for i, item in enumerate(out):
        pos_map[i] = len(new_out)
        if i in produced:
            new_out.extend(produced[i])
        else:
            new_out.append(item)
    out = new_out
    pending_idx = [(pos_map[pos], k, p)
                   for pos, k, p in pending_idx]

    # 无采样面：邻面主导 → 同类主导 → 保留待勘。
    # AOA 参照无效时整段借级禁用：候选面必须保持
    # pending（参照无效≠证据可借邻面补——邻面绿级
    # 多为既有面而非本批判级，借之即把参照失败
    # 洗成落级，fail-open 换形）。
    if pending_idx and _aoa_invalid:
        for _idx, _src, _p in pending_idx:
            stats["faces_kept_pending"] += 1
            _book(_src, "veg_pending", _frame_area(_p))
        stats["aoa_invalid_neighbor_fallback_disabled"] = \
            len(pending_idx)
        pending_idx = []
    if pending_idx:
        graded = [(k2, p2) for k2, p2 in out
                  if k2 in ("veg_slow", "veg_walk")
                  and p2 is not None and not p2.is_empty]
        for idx, src, p in pending_idx:
            kind = None
            try:
                buf = p.buffer(27.0)
                acc = {}
                for k2, p2 in graded:
                    if p2.intersects(buf):
                        acc[k2] = acc.get(k2, 0.0) + \
                            p2.intersection(buf).area
                if acc:
                    kind = max(acc, key=lambda kk: acc[kk])
                    stats["faces_neighbor"] += 1
            except Exception:
                kind = None
            _method = "neighbor" if kind is not None else None
            if kind is None and graded_by_source.get(src):
                acc = {kk: vv for kk, vv in graded_by_source[src].items()
                       if kk in ("veg_slow", "veg_walk")}
                kind = max(acc, key=lambda kk: acc[kk]) if acc else None
                stats["faces_kind_dominant"] += 1
                _method = "kind_dominant"
            if kind is None:
                stats["faces_kept_pending"] += 1
                _book(src, "veg_pending", _frame_area(p))
                continue
            if src == "green_ground" and kind in ("forest", "forest_provisional"):
                kind = "veg_slow"      # 身份下限 406（同上）
            # 整面推断同样圆角外边界（菱角修复同上）；
            # 守卫不过回退原面。面积账按圆滑后几何记。
            _rounded, _r_info = _smooth_block_partition(
                [(kind, p)], p, kind)
            _p_out = _uu_relax(
                [g for _kk, g in _rounded]) if _r_info else p
            try:
                _p_out = _p_out.intersection(p)
            except Exception:
                pass
            if _p_out is None or _p_out.is_empty:
                _p_out = p
            if _r_info:
                _sm = stats.setdefault(
                    "block_boundary_smoothing", {
                        "faces": 0, "boundary_before_m": 0.0,
                        "boundary_after_m": 0.0,
                        "sigma_m": 8.0})
                _sm["faces"] += 1
            out[idx] = (kind, _p_out)
            if kind in ("veg_slow", "veg_walk"):
                inferred_polys.append(_p_out)
            _book(src, kind, _frame_area(_p_out))
            if _method:
                stats[f"area_{_method}_m2"] += _frame_area(p)

    # 封顶几何交后续工序（见 _capped_polys 注）；平滑
    # 后界线微移不影响重叠标记的 50% 判据量级。
    try:
        grid._lit_capped_410_polys = _capped_polys
    except Exception:
        pass
    stats["lit_capped_410_pieces"] = len(_capped_polys)
    stats["area_accounted_m2"] = round(
        stats["area_graded_m2"] + stats["area_provisional405_m2"]
        + stats["area_pending_m2"], 1)
    stats["area_conservation_delta_m2"] = round(
        stats["area_accounted_m2"] - stats["area_in_m2"], 1)
    for key in ("area_in_m2", "area_graded_m2", "area_direct_m2",
                "area_neighbor_m2", "area_kind_dominant_m2",
                "area_provisional405_m2", "area_pending_m2"):
        stats[key] = round(float(stats[key]), 1)
    stats["by_grade_m2"] = {kk: round(float(vv), 1)
                            for kk, vv in
                            sorted(stats["by_grade_m2"].items())}
    stats["by_source_m2"] = {kk: round(float(vv), 1)
                             for kk, vv in
                             sorted(stats["by_source_m2"].items())}
    return out, stats, inferred_polys
