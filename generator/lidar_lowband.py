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

BAND_LO, BAND_HI = 0.3, 2.0          # 身体带（m）
GND_GATE = 0.15                      # 地面回波门（pts/m²）
COVER_MIN = 0.80                     # 林分内有点格覆盖率下限
# 410 候选门（v1.6 定值；c3 口径为主、高度带口径为平行代行）
GATE410_C3, GATE410_C3_HI = 0.06, 0.10
GATE410_HB, GATE410_HB_HI = 0.055, 0.113
CAND_CELL = 9.0                      # 候选检出格（m）
CAND_MIN_CELLS = 2                   # 候选最小连通格数（≈162 m²）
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
BANK_MIN_AREA = 60.0


def bank_mask_faces(grid):
    """陡岸密植面生成（v6.52 临摹）：坡度 ≥0.35（3 m 格）
    且有冠层的连通域 → 408 面（图面坐标）。成图里台地/
    停车场边缘的成线密植带常既无 OSM 林地多边形、冠层
    又窄到形不成林冠面，带是制图员按地形直接画的——本
    函数按同一证据（岸坡＋冠层掩膜）生成面。调用方负责
    与已有植被面/铺装面求差（只补空白）并裁帧。"""
    from scipy import ndimage as _ndi
    from shapely.geometry import box as _box
    from shapely.ops import unary_union as _uu
    slope = _slope3_grid(grid)
    mh = grid.maxh3
    if slope is None or mh is None:
        return []
    # 阈值口径（QE 实测标定）：成图岸带是整面岸坡（坡面
    # ≥约 0.2 的植被面），不是最陡的坎芯——0.35 只剩窄
    # 线、带读不出来；0.22＋1 格膨胀补孔后与成图带宽
    # 相当。定级仍为 408（成图岸带采样 #8EF76C≈408 色）。
    mask = (slope >= 0.22) & (mh >= CANOPY_MIN_H)
    if not mask.any():
        return []
    mask = _ndi.binary_dilation(mask,
                                structure=np.ones((3, 3)))
    mask &= mh >= CANOPY_MIN_H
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
            except Exception:
                continue
            sm = _smooth_poly(part)
            for q in LowBandGrid._polygonal_parts(sm):
                if q.area >= 150.0:
                    out.append(grid.poly_to_xy(q))
    return out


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
                 g_half, d_half, d_step, has_c3, source_note):
        self.lat0, self.lon0 = lat0, lon0
        self.kx, self.ky = kx, ky
        self._cos, self._sin = cos_d, sin_d
        self.band, self.tot, self.gnd = band, tot, gnd
        self.band_c3 = band_c3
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
        cov = float((tot > 0).sum()) / ncells if ncells else 0.0
        feats = {
            "lb_dens": nb / ncells,
            "lb_occ1": float((band > 0).mean()),
            "lb_share": nb / nt if nt > 0 else float("nan"),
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
        source_note=f"预计算点云特征格（{Path(path).name}）")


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
                     f"{'有' if has_c3 else '无'})"))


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
    _best, _best_m = None, 1000.0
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
        if _dist < _best_m:
            _best, _best_m = _p, _dist
    if _best is not None:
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
    grade_col = {405: "#ffffff", 406: "#C2FFBA", 407: "#C2FFBA",
                 408: "#8AFF73", 409: "#8AFF73", 410: "#3DFF17"}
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
