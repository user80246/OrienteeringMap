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

    def poly_to_en(self, poly):
        from shapely.geometry import Polygon, MultiPolygon
        def conv(p):
            return Polygon([self.to_en(x, y)
                            for x, y in p.exterior.coords])
        if isinstance(poly, MultiPolygon):
            return MultiPolygon([conv(p) for p in poly.geoms])
        return conv(poly)

    def poly_to_xy(self, poly):
        from shapely.geometry import Polygon, MultiPolygon
        def conv(p):
            return Polygon([self.to_xy(e, n)
                            for e, n in p.exterior.coords])
        if isinstance(poly, MultiPolygon):
            return MultiPolygon([conv(p) for p in poly.geoms])
        return conv(poly)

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

    def share_grid9(self):
        """9 m 格的候选检出份额面（c3 口径优先）：返回
        (share 数组, has_c3, 格边长, 原点 e0/n1)。"""
        g = self.g_half
        n1m = self.band.shape[0]
        k = int(CAND_CELL)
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
        return share, has, k, (-g, g)


# ------------------------------------------------------------------
# 数据源 1：预计算 npz（校准帧）
# ------------------------------------------------------------------

def _grid_from_npz(path, proj):
    side = Path(str(path) + ".json")
    if not side.exists():
        side = Path(path).with_suffix(".json")
    meta = json.loads(side.read_text(encoding="utf-8"))
    z = np.load(path)
    return LowBandGrid(
        proj.lat0, proj.lon0, proj.kx, proj.ky, proj._cos, proj._sin,
        band=z["band"].astype(np.float64),
        tot=z["tot"].astype(np.float64),
        gnd=z["gnd"].astype(np.float64),
        band_c3=(z["band_c3"].astype(np.float64)
                 if "band_c3" in z.files else None),
        maxh3=z["maxh"] if "maxh" in z.files else None,
        dtm3=z["dtm"] if "dtm" in z.files else None,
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
    """按数据源顺序取本图框的低带格；无覆盖返回 (None, 原因)。"""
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
    return None, "未配置点云数据源（ORIMAP_LIDAR_DIR / ORIMAP_LIDAR_NPZ）"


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
             "caliber": "c3" if grid.has_c3 else "height-band"}
    share9, has_c3, k, (e0, n1) = grid.share_grid9()
    candidates = []
    for r in records:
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
        # ---- 默认级阶梯 / 倾斜 ----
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
