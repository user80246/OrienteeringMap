# -*- coding: utf-8 -*-
"""集成轮（2026-11-25）：四件已验证成果的生产接入。

本模块只做接入、不改口径：
1. M1 零点——不在本模块：lidar_data/cloud2022-qe-m1.npz
   ＋ lidar_lowband.load_grid 的 M1 戳优先（同锚并列时）。
2. 两层入口开口护栏（twolayer-trial 口径）：低带
   （0.3–2 m，占比 ≥0.15、tot ≥6）找斑块（≥8 m²）；
   合并 sub-6 复合体内、夹在 ≥2 个低带斑块之间的低带
   间隙＝贯通开口——绿面必须让开（差分切除），合并图
   只查连接、绝不据此合并或涂绿。
3. 深级落位门（2026-11-25 13:48 Lijian 定，取代臂 B
   落位掩膜）：深级（408/409/410）只画在低高度带有
   回波体现的格上。实际用带＝0.3–2 m（M1 npz 自带
   band 键、npz 自身帧内使用）：规则原定 0.3–3 m，
   但 npz 无 2–3 m 独立键（mid 为 2–6 m 聚合），拼
   不出 0.3–3，按集成轮追加规矩用 0.3–2 并在此注
   明。带占比＝band/tot，tot ≥6 且占比 ≥0.05 才算
   体现。未体现部分转待定（forest_unknown 数据层、
   无填充），双字段记「地面身份／通行等级＝待定」。
4. 床体入口（bed-entrance 口径）：CoV 2022 正射纹理
   （0.5 m 格：平滑浓绿 ExG≥50/质地 std≤6.5、粗灌
   std≥15/ExG≥35；质地 std＝灰度均值格 3×3 窗口 std，
   按原轮发布清单再生调谐重建）＋语境门（环周铺
   装·建筑或 garden 园区）＋ maxh 排除护栏，成「栽
   植床」候选对象；无管理证据不落 520，图面按待定
   口径无填充。

帧：引擎面为图面 (x, y)；格为真北 (e, n)（建格锚
49.2417, -123.1120）。互转用 LowBandGrid 的 cos/sin
仿射（保孔洞，不用 poly_to_en 的外环近似）。
"""
import json
import math
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from shapely.affinity import affine_transform
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

GREEN_KINDS = ("veg_slow", "veg_walk", "veg_fight",
               "under_slow", "under_fight")
DEEP_KINDS = ("veg_walk", "veg_fight", "under_fight")
DEEP_OF_KIND = {"veg_walk": 408, "under_fight": 409,
                "veg_fight": 410}
MIN_PART = 8.0          # 试区斑块最小面积（切后碎片下限）
LOW_SHARE = 0.15
MIN_TOT = 6

_BASE = Path(__file__).resolve().parent
ORTHO_DIR = _BASE / "datasets" / "cov-ortho-2022" / "geotiff"
# v6.58 甲1（2026-12-04）：床体派生格随包后备——实验室用
# _ortho_window＋原始瓦片算出的两窗口 (ExG 均值, 质地 std)
# 0.5 m 格，与瓦片路径逐格同源；瓦片缺失时 bed_objects
# 改消费本格，杜绝 v6.57「瓦片未随包→静默 0 候选」缺陷。
BED_CACHE_DIR = _BASE / "datasets" / "cov-ortho-2022" / "bed-cache"
BED_CACHE_FILE = BED_CACHE_DIR / "bed-windows.npz"
BED_WINDOWS = [(-220.0, -30.0, 35.0, 120.0),
               (-200.0, 60.0, -140.0, 30.0)]
BUILD_LAT, BUILD_LON = 49.2417, -123.1120
BAND_SHARE_MIN = 0.05   # 0.3–2 m 带「体现」噪声底
BAND_TOT_MIN = 6        # 体现判定的最小总回波数


# ------------------------------------------------------------------
# 帧/栅格小工具
# ------------------------------------------------------------------

def _to_en(geom, grid):
    c, s = grid._cos, grid._sin
    return affine_transform(geom, [c, s, -s, c, 0.0, 0.0])


def _to_xy(geom, grid):
    c, s = grid._cos, grid._sin
    return affine_transform(geom, [c, -s, s, c, 0.0, 0.0])


def _polys(geom):
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(_polys(g))
    return out


def _rasterise(poly_en, grid, iy0, iy1, ix0, ix1):
    """面（e/n）→ 窗口内 bool 掩膜（引擎 unit_feats 口径）。"""
    g = grid.g_half
    w, h = ix1 - ix0, iy1 - iy0
    img = Image.new("1", (w, h), 0)
    dr = ImageDraw.Draw(img)

    def px(e, n):
        return (e + g - ix0, (g - n) - iy0)

    for p in _polys(poly_en):
        dr.polygon([px(e, n) for e, n in p.exterior.coords],
                   fill=1)
        for ring in p.interiors:
            dr.polygon([px(e, n) for e, n in ring.coords],
                       fill=0)
    return np.asarray(img, dtype=bool)


def _mask_window(grid, poly_en):
    minx, miny, maxx, maxy = poly_en.bounds
    iy0, iy1, ix0, ix1 = grid._win1(minx, maxx, miny, maxy)
    return iy0, iy1, ix0, ix1


def _cells_to_polys_en(mask, iy0, ix0, g):
    """bool 掩膜（窗口偏移 iy0/ix0）→ (e, n) 多边形列表。"""
    from rasterio.features import shapes
    from rasterio.transform import Affine
    tr = Affine(1.0, 0.0, ix0 - g, 0.0, -1.0, g - iy0)
    out = []
    for geom, val in shapes(mask.astype(np.uint8), mask=mask,
                            transform=tr):
        if val != 1:
            continue
        from shapely.geometry import shape
        out.extend(_polys(shape(geom)))
    return out


# ------------------------------------------------------------------
# 2. 两层入口：贯通开口护栏
# ------------------------------------------------------------------

def compute_openings(grid, paved_polys_en):
    """返回 (开口面列表[(e,n) Polygon], 统计 dict)。"""
    band = np.asarray(grid.band, dtype=np.float64)
    mid = (np.asarray(grid.mid, dtype=np.float64)
           if grid.mid is not None else np.zeros_like(band))
    tot = np.asarray(grid.tot, dtype=np.float64)
    obs = tot >= MIN_TOT
    with np.errstate(invalid="ignore", divide="ignore"):
        low_share = np.where(obs, band / np.maximum(tot, 1), 0.0)
        sub_share = np.where(obs, (band + mid)
                             / np.maximum(tot, 1), 0.0)
    g = grid.g_half
    road = np.zeros(band.shape, dtype=bool)
    if paved_polys_en:
        img = Image.new("1", (band.shape[1], band.shape[0]), 0)
        dr = ImageDraw.Draw(img)
        for p in paved_polys_en:
            for q in _polys(p):
                dr.polygon([(e + g, g - n)
                            for e, n in q.exterior.coords], fill=1)
        road = np.asarray(img, dtype=bool)
    low_mask = (low_share >= LOW_SHARE) & obs & ~road
    sub_mask = (sub_share >= LOW_SHARE) & obs & ~road
    st8 = np.ones((3, 3), bool)
    lab_low, _ = ndimage.label(low_mask, structure=st8)
    sizes = ndimage.sum(low_mask, lab_low,
                        range(1, lab_low.max() + 1)) \
        if lab_low.max() else np.array([])
    keep = np.zeros(lab_low.max() + 1, bool)
    for i, sz in enumerate(sizes, start=1):
        keep[i] = sz >= MIN_PART
    patch_id = np.where(keep[lab_low], lab_low, 0)
    lab_sub, n_sub = ndimage.label(sub_mask, structure=st8)
    openings = []
    n_gap = 0
    for cid in range(1, n_sub + 1):
        comp = lab_sub == cid
        if not comp.any():
            continue
        pids = np.unique(patch_id[comp])
        pids = pids[pids > 0]
        if len(pids) < 1:
            continue
        gap = comp & (patch_id == 0)
        if not gap.any():
            continue
        lab_gap, n_gap_c = ndimage.label(gap, structure=st8)
        for gid in range(1, n_gap_c + 1):
            gm = lab_gap == gid
            if gm.sum() < 1:
                continue
            touch = np.unique(patch_id[ndimage.binary_dilation(
                gm, structure=st8)])
            touch = touch[touch > 0]
            if len(touch) >= 2:
                n_gap += 1
                ys, xs = np.where(gm)
                polys = _cells_to_polys_en(
                    gm[ys.min():ys.max() + 1, xs.min():xs.max() + 1],
                    ys.min(), xs.min(), g)
                openings.extend(polys)
    area = sum(p.area for p in openings)
    return openings, {"n": len(openings), "area": area,
                      "n_gap_components": n_gap}


def apply_opening_guard(areas, canopy_draw, grid, log=print):
    """绿面差分切除贯通开口。返回 (areas, canopy_draw, stats)。"""
    paved_en = []
    for k, p in areas:
        if k == "paved":
            paved_en.extend(_polys(_to_en(p, grid)))
    openings, ostats = compute_openings(grid, paved_en)
    if not openings:
        log("  集成：两层开口护栏——未检出贯通开口，跳过")
        return areas, canopy_draw, {"openings": ostats}
    tree = STRtree(openings)

    def _cut(lst):
        out, cut_area, touched = [], 0.0, 0
        for kind, poly in lst:
            if kind not in GREEN_KINDS or poly is None \
                    or poly.is_empty:
                out.append((kind, poly))
                continue
            pen = _to_en(poly, grid)
            idx = tree.query(pen, predicate="intersects")
            if len(idx) == 0:
                out.append((kind, poly))
                continue
            ops = [openings[i] for i in idx]
            rest = pen.difference(unary_union(ops))
            cut_area += pen.area - rest.area
            if pen.area - rest.area > 0.01:
                touched += 1
            for q in _polys(rest):
                if q.area >= MIN_PART:
                    out.append((kind, _to_xy(q, grid)))
        return out, cut_area, touched

    areas, ca, ta = _cut(areas)
    canopy_draw, cc, tc = _cut(canopy_draw)
    stats = {"openings": ostats, "cut_area": ca + cc,
             "faces_touched": ta + tc}
    log(f"  集成：两层开口护栏——贯通开口 {ostats['n']} 处/"
        f"{ostats['area']:.0f} m²，绿面切除 {ca + cc:.0f} m²"
        f"（{ta + tc} 面）")
    return areas, canopy_draw, stats


# ------------------------------------------------------------------
# 3. 深级落位门（低带规则，2026-11-25 Lijian 定）
# ------------------------------------------------------------------

def _band_presence_mask(grid):
    """0.3–2 m 低带「体现」掩膜（引擎格帧，1 m 格）。

    只用 M1 npz 自带 band/tot 键、在 npz 自身帧内使用
    （不另起原点重建任何格）。带占比＝band/tot；
    tot ≥BAND_TOT_MIN 且占比 ≥BAND_SHARE_MIN 才算体现。
    """
    band = np.asarray(grid.band, dtype=np.float64)
    tot = np.asarray(grid.tot, dtype=np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        share = np.where(tot >= BAND_TOT_MIN,
                         band / np.maximum(tot, 1.0), 0.0)
    return share >= BAND_SHARE_MIN


def apply_deep_grade_gate(areas, canopy_draw, grid, log=print):
    """深级只保留在 0.3–2 m 带体现的格上；未体现转待定。

    返回 (areas, canopy_draw, stats)；待定部分以
    forest_unknown 追加进 areas（数据层、无填充），并在
    stats['dual_fields'] 逐条记双字段。
    """
    pres = _band_presence_mask(grid)
    g = grid.g_half
    stats = {"kept_deep_area": 0.0, "pending_area": 0.0,
             "pending_faces": 0, "dual_fields": []}

    def _gate(lst, is_areas):
        out = []
        for kind, poly in lst:
            if kind not in DEEP_KINDS or poly is None \
                    or poly.is_empty:
                out.append((kind, poly))
                continue
            pen = _to_en(poly, grid)
            iy0, iy1, ix0, ix1 = _mask_window(grid, pen)
            if iy1 <= iy0 or ix1 <= ix0:
                out.append((kind, poly))
                continue
            fm = _rasterise(pen, grid, iy0, iy1, ix0, ix1)
            pres_w = pres[iy0:iy1, ix0:ix1]
            demote = fm & ~pres_w
            stats["kept_deep_area"] += float((fm & pres_w).sum())
            if not demote.any():
                out.append((kind, poly))
                continue
            dpolys = _cells_to_polys_en(demote, iy0, ix0, g)
            demote_u = unary_union(dpolys) if dpolys else None
            kept = pen if demote_u is None \
                else pen.difference(demote_u)
            for q in _polys(kept):
                if q.area >= 1.0:
                    out.append((kind, _to_xy(q, grid)))
            n_dem = 0
            for q in dpolys:
                qq = q.intersection(pen)
                for r in _polys(qq):
                    if r.area >= 1.0:
                        stats["pending_area"] += r.area
                        n_dem += 1
                        areas.append(
                            ("forest_unknown", _to_xy(r, grid)))
                        stats["dual_fields"].append({
                            "identity": "forest/undergrowth"
                                        "（原深级面）",
                            "grade": "待定",
                            "from_kind": kind,
                            "from_grade": DEEP_OF_KIND[kind],
                            "area": round(r.area, 1),
                            "evidence": "0.3–2 m 带未体现"
                                        "（带占比 <0.05 或 tot <6）"})
            stats["pending_faces"] += n_dem
        return out

    areas = _gate(areas, True)
    canopy_draw = _gate(canopy_draw, False)
    log(f"  集成：深级落位门（0.3–2 m 带规则）——体现格"
        f"保留 {stats['kept_deep_area']:.0f} m²，未体现转"
        f"待定 {stats['pending_area']:.0f} m²"
        f"（{stats['pending_faces']} 面，forest_unknown）")
    return areas, canopy_draw, stats


# ------------------------------------------------------------------
# 4. 床体入口
# ------------------------------------------------------------------

def _tile_cache_cov_dir(tile_service):
    """统一瓦片服务的下载缓存内 CoV 2022 GeoTIFF 目录。

    缓存根取 tile_service.CACHE_ROOT（缺失时退
    ORIMAP_TILE_CACHE 环境变量）；都无则返回 None。
    """
    root = getattr(tile_service, "CACHE_ROOT", None)
    if root is None:
        root = os.environ.get("ORIMAP_TILE_CACHE") or None
    if root is None:
        return None
    return Path(root) / "cov2022" / "geotiff"


def _cov_tiles_for_window(e0, e1, n0, n1, log=None):
    """经统一瓦片服务（tile_service）取 CoV 2022 瓦片列表。

    返回 (tiles, source, attempt)：
    - tiles：[Path]——本地归档瓦片优先（cov_local_tiles，
      逐个哈希登记）；本地为空时按窗口 lon/lat 范围向门户
      取名（cov_facet_names）并尝试下载（cov_try_download），
      下载/解码产出的 tif 若落在瓦片缓存目录
      CACHE_ROOT/cov2022/geotiff/ 则纳入列表再试，下载后
      归档目录新增的瓦片同样纳入。
    - source："geotiff"（本地归档）／"geotiff-download"
      （下载所得）／None（无可用瓦片）。
    - attempt：下载尝试记录 dict（本地为空时才有）：
      {"names": [...], "results": {name: status}}；
      本地有瓦片时为 None。
    本函数不自带任何下载逻辑，只调 tile_service。
    """
    logf = log if log is not None else print
    try:
        import tile_service
    except Exception as e:
        logf("  集成：床体入口——统一瓦片服务 tile_service "
             f"不可用（{e}），无本地瓦片列表")
        return [], None, {"names": [],
                          "results": {},
                          "error": f"tile_service import failed: {e}"}
    tiles = [Path(p) for p in tile_service.cov_local_tiles(logf)]
    if tiles:
        return tiles, "geotiff", None
    # 本地无归档瓦片：按窗口 lon/lat 范围取名并尝试后台下载
    kx = 111319.9 * math.cos(math.radians(BUILD_LAT))
    ky = 111319.9
    lon0, lon1 = BUILD_LON + e0 / kx, BUILD_LON + e1 / kx
    lat0, lat1 = BUILD_LAT + n0 / ky, BUILD_LAT + n1 / ky
    names = list(tile_service.cov_facet_names(
        min(lon0, lon1), min(lat0, lat1),
        max(lon0, lon1), max(lat0, lat1), logf))
    attempt = {"names": names, "results": {}}
    if not names:
        logf("  集成：床体入口——本地无 CoV 2022 归档瓦片，"
             "门户 API 对该窗口无覆盖瓦片名，未尝试下载")
        return [], None, attempt
    attempt["results"] = dict(
        tile_service.cov_try_download(names, logf))
    logf("  集成：床体入口——本地无归档瓦片，已尝试后台下载 "
         f"{len(names)} 块：{attempt['results']}")
    cache_dir = _tile_cache_cov_dir(tile_service)
    if cache_dir is not None and cache_dir.is_dir():
        dl = sorted(cache_dir.glob("*.tif"))
        if dl:
            return dl, "geotiff-download", attempt
    tiles = [Path(p) for p in tile_service.cov_local_tiles(logf)]
    if tiles:
        return tiles, "geotiff-download", attempt
    return [], None, attempt


def _missing_reason(attempt):
    """无可用瓦片时的细化原因码（attempt 为
    _cov_tiles_for_window 的下载尝试记录）。"""
    if attempt is None:
        # 本地有瓦片但窗口不在覆盖内（原口径）
        return "outside_coverage"
    if attempt.get("error"):
        return "no_tile_files"
    names = attempt.get("names") or []
    if not names:
        # 门户 API 无覆盖
        return "outside_coverage"
    vals = [str(v) for v in (attempt.get("results") or {}).values()]
    if any("403" in v or "blocked" in v for v in vals):
        return "download_blocked"
    if any("decode" in v for v in vals):
        return "decode_unavailable"
    # 本地与下载皆无
    return "no_tile_files"


def _ortho_window_detailed(e0, e1, n0, n1, cell=0.5, log=None):
    """CoV 2022 正射（建格帧窗口）→ (ExG 均值, 质地 std)
    的 0.5 m 格。原生像素块聚合出均值格；质地 std 取灰
    度均值格的 3×3 窗口 std（集成轮再生调谐结论：格内
    原生 std 口径对象碎裂、对原轮发布清单仅命中 3/12；
    窗口 std 命中 10/12——按原轮清单重建其构造）。

    瓦片列表经统一瓦片服务 tile_service 获取（本地归档
    优先，缺失时尝试门户下载，见 _cov_tiles_for_window）。
    返回 (got, reason, info)：info 含 data_source
    （"geotiff"/"geotiff-download"）与 download_attempt
    （下载尝试记录，无尝试时 None）。"""
    import rasterio
    from rasterio.windows import Window
    from rasterio.warp import transform as warp_transform
    # (e, n) 建格帧 → lat/lon（锚点线性化，与引擎 Projector
    # 同常数族：kx 由纬度余弦定，ky 取 111319.9）
    kx = 111319.9 * math.cos(math.radians(BUILD_LAT))
    ky = 111319.9
    lons = [BUILD_LON + e0 / kx, BUILD_LON + e1 / kx]
    lats = [BUILD_LAT + n0 / ky, BUILD_LAT + n1 / ky]
    tiles, tile_source, attempt = _cov_tiles_for_window(
        e0, e1, n0, n1, log=log)
    info = {"data_source": tile_source,
            "download_attempt": attempt}
    gw = int(round((e1 - e0) / cell))
    gh = int(round((n1 - n0) / cell))
    s_exg = np.zeros((gh, gw))
    s_g = np.zeros((gh, gw))
    cnt = np.zeros((gh, gw))
    hit = False
    for tp in tiles:
        with rasterio.open(tp) as ds:
            xs, ys = warp_transform(
                "EPSG:4326", ds.crs,
                [min(lons), max(lons)], [min(lats), max(lats)])
            px = [(x - ds.transform.c) / ds.transform.a
                  for x in xs]
            py = [(y - ds.transform.f) / ds.transform.e
                  for y in ys]
            c0 = int(max(0, min(px)))
            c1 = int(min(ds.width, max(px)))
            r0 = int(max(0, min(py)))
            r1 = int(min(ds.height, max(py)))
            if c1 - c0 < 10 or r1 - r0 < 10:
                continue
            hit = True
            data = ds.read((1, 2, 3),
                           window=Window(c0, r0, c1 - c0, r1 - r0)
                           ).astype(np.float64)
            lon_t, lat_t = warp_transform(
                ds.crs, "EPSG:4326",
                [ds.transform.c + c0 * ds.transform.a,
                 ds.transform.c + c1 * ds.transform.a],
                [ds.transform.f + r0 * ds.transform.e,
                 ds.transform.f + r1 * ds.transform.e])
            exg = 2 * data[1] - data[0] - data[2]
            gray = data.mean(axis=0)
            H, W = exg.shape
            fx = (np.linspace(lon_t[0], lon_t[1], W) - BUILD_LON) \
                * kx
            fy = (np.linspace(lat_t[0], lat_t[1], H) - BUILD_LAT) \
                * ky
            gx = ((fx - e0) / cell).astype(int)
            gy = ((n1 - fy) / cell).astype(int)
            GX, GY = np.meshgrid(gx, gy)
            ok = (GX >= 0) & (GX < gw) & (GY >= 0) & (GY < gh)
            idx = np.where(ok)
            lin = GY[idx] * gw + GX[idx]
            np.add.at(s_exg.ravel(), lin, exg[idx])
            np.add.at(s_g.ravel(), lin, gray[idx])
            np.add.at(cnt.ravel(), lin, 1.0)
    if not hit:
        # v6.58 甲1：区分无结果原因；瓦片经统一瓦片服务
        # 获取后原因码细化（见 _missing_reason）：本地有瓦
        # 片但窗口不在覆盖内／门户 API 无覆盖→
        # outside_coverage，下载被拦→download_blocked，
        # 解码不可用→decode_unavailable，本地与下载皆无
        # →no_tile_files（detail 注明已尝试下载及结果）。
        return None, _missing_reason(attempt), info
    with np.errstate(invalid="ignore", divide="ignore"):
        m_exg = np.where(cnt > 0, s_exg / np.maximum(cnt, 1),
                         np.nan)
        m_g = np.where(cnt > 0, s_g / np.maximum(cnt, 1),
                       np.nan)
    fill = np.nanmean(m_g)
    x = np.where(np.isnan(m_g), fill, m_g)
    mu = ndimage.uniform_filter(x, size=3)
    var = ndimage.uniform_filter(x * x, size=3) - mu * mu
    std_g = np.sqrt(np.maximum(var, 0))
    return (m_exg, std_g), "ok", info


def _ortho_window(e0, e1, n0, n1, cell=0.5):
    """兼容包装：只返回格（或 None）；原因码走
    _ortho_window_detailed。"""
    got, _reason, _info = _ortho_window_detailed(e0, e1, n0, n1,
                                                 cell=cell)
    return got


def _bed_cache_window(e0, e1, n0, n1, cell=0.5):
    """随包派生格（bed-cache）→ 指定窗口的 (m_exg, std_g)。

    文件不存在、窗口元数据不匹配或格形不符时返回 None
    （由调用层按数据缺失大声失败处理，不在此静默兜底）。
    """
    if not BED_CACHE_FILE.exists():
        return None
    try:
        z = np.load(BED_CACHE_FILE)
        wins = np.asarray(z["windows"], dtype=np.float64)
        idx = None
        for i, w in enumerate(wins):
            if np.allclose(w, [e0, e1, n0, n1]):
                idx = i
                break
        if idx is None:
            return None
        m_exg = np.asarray(z[f"w{idx}_m_exg"],
                           dtype=np.float64)
        std_g = np.asarray(z[f"w{idx}_std_g"],
                           dtype=np.float64)
        gw = int(round((e1 - e0) / cell))
        gh = int(round((n1 - n0) / cell))
        if m_exg.shape != (gh, gw) or std_g.shape != (gh, gw):
            return None
        return m_exg, std_g
    except Exception:
        return None


def bed_objects(grid, areas, buildings_xy, log=print):
    """床体候选对象（引擎 (x, y) 面列表）＋统计。

    窗口（建格帧）：圆顶北 E −220..−30, N +35..+120；
    山顶 E −200..+60, N −140..+30。
    """
    windows = BED_WINDOWS
    g = grid.g_half
    # maxh3（3 m 格，引擎 e/n 帧）→ 建格帧采样护栏
    maxh3 = np.asarray(grid.maxh3, dtype=np.float64) \
        if grid.maxh3 is not None else None
    d_half, d_step = grid.d_half, grid.d_step
    de = (BUILD_LON - grid.lon0) * grid.kx
    dn = (BUILD_LAT - grid.lat0) * grid.ky

    def maxh_at_build(e_b, n_b):
        if maxh3 is None:
            return 0.0
        e_e, n_e = e_b + de, n_b + dn
        ix = int((e_e + d_half) / d_step)
        iy = int((d_half - n_e) / d_step)
        if 0 <= iy < maxh3.shape[0] and 0 <= ix < maxh3.shape[1]:
            v = maxh3[iy, ix]
            return float(v) if v > -9000 else 0.0
        return 0.0

    # 语境：garden 面（建格帧）与铺装+建筑（建格帧多边形）
    garden_en, hard_en = [], []
    for k, p in areas:
        if k == "garden":
            garden_en.extend(_polys(_to_en(p, grid)))
        elif k == "paved":
            hard_en.extend(_polys(_to_en(p, grid)))
    # areas 的 (e,n) 是引擎帧；床体窗口在建格帧——整体平移
    from shapely.affinity import translate
    garden_b = [translate(p, xoff=-de, yoff=-dn)
                for p in garden_en]
    hard_b = [translate(p, xoff=-de, yoff=-dn) for p in hard_en]
    bld_b = []
    for p in buildings_xy or []:
        bld_b.extend(_polys(translate(
            _to_en(p, grid), xoff=-de, yoff=-dn)))
    hard_u = unary_union(hard_b + bld_b) if (hard_b or bld_b) \
        else None
    garden_u = unary_union(garden_b) if garden_b else None

    out, stats = [], {"n": 0, "area": 0.0, "per_window": [],
                      "data_missing": False,
                      "data_source": [],
                      "missing_windows": []}
    st8 = np.ones((3, 3), bool)
    for wi, (e0, e1, n0, n1) in enumerate(windows):
        got, reason, winfo = _ortho_window_detailed(
            e0, e1, n0, n1, log=log)
        source = winfo.get("data_source") or "geotiff"
        attempt = winfo.get("download_attempt")
        if got is None:
            got = _bed_cache_window(e0, e1, n0, n1)
            if got is not None:
                source = "bed-cache"
                log(f"  集成：床体入口——窗口 {wi + 1}（建格帧 "
                    f"E {e0:.0f}..{e1:.0f}, N {n0:.0f}..{n1:.0f}）"
                    f"原始瓦片不可用（{reason}），改用随包派生格 "
                    f"bed-cache（与瓦片路径同源）")
            else:
                # v6.58 甲1 大声失败：瓦片与随包后备都不可用
                # ——明示数据缺失，禁止静默 0 候选（v6.57 缺陷）。
                stats["data_missing"] = True
                _detail = ("正射数据缺失（原始瓦片与随包派生格 "
                           "bed-cache 均不可用）；该窗口床体候选 "
                           "为空系数据缺失，而非无床体")
                if attempt is not None:
                    _detail += ("；本地归档无瓦片，已尝试统一瓦片"
                                "服务后台下载：names="
                                f"{attempt.get('names')}，results="
                                f"{attempt.get('results')}")
                    if attempt.get("error"):
                        _detail += f"；瓦片服务异常：{attempt['error']}"
                stats["missing_windows"].append({
                    "window": [e0, e1, n0, n1],
                    "reason": reason,
                    "detail": _detail,
                    "download_attempt": attempt})
                log(f"  ⚠ 集成：床体入口数据缺失——窗口 {wi + 1}"
                    f"（建格帧 E {e0:.0f}..{e1:.0f}, "
                    f"N {n0:.0f}..{n1:.0f}）正射数据缺失：原始瓦片"
                    f"不可用（{reason}）且随包派生格 bed-cache "
                    f"不可用；该窗口床体候选为空系数据缺失，"
                    f"而非无床体（data_missing 已记入 stats）"
                    + (f"；下载尝试结果：{attempt.get('results')}"
                       if attempt is not None else ""))
                stats["per_window"].append((0, 0.0))
                stats["data_source"].append("missing")
                continue
        stats["data_source"].append(source)
        m_exg, std_g = got
        gh, gw = m_exg.shape
        smooth = (m_exg >= 50) & (std_g <= 6.5)
        coarse = (std_g >= 15) & (m_exg >= 35)
        cand = (smooth | coarse) & ~np.isnan(m_exg)
        # maxh 护栏：格中心 maxh ≥10 m 的格剔除
        if maxh3 is not None:
            es = e0 + (np.arange(gw) + 0.5) * 0.5
            ns = n1 - (np.arange(gh) + 0.5) * 0.5
            mh = np.array([[maxh_at_build(e, n) for e in es]
                           for n in ns], dtype=np.float32)
            cand &= mh < 10.0
        lab, nn = ndimage.label(cand, structure=st8)
        n_win, a_win = 0, 0.0
        for cid in range(1, nn + 1):
            m = lab == cid
            area = float(m.sum()) * 0.25
            if area < 10.0:
                continue
            ys, xs = np.where(m)
            # 用窗口格坐标直接构面（0.5 m 格，建格帧）
            from rasterio.features import shapes
            from rasterio.transform import Affine
            tr = Affine(0.5, 0.0, e0 + xs.min() * 0.5,
                        0.0, -0.5, n1 - ys.min() * 0.5)
            from shapely.geometry import shape
            parts = []
            sub = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            for geom, val in shapes(sub.astype(np.uint8), mask=sub,
                                    transform=tr):
                if val == 1:
                    parts.append(shape(geom))
            if not parts:
                continue
            # 8 连通组分＝一个对象：shapes 按 4 连通拆出的
            # 碎片先并回，再以微缓冲消除对角点接触造成的
            # MultiPolygon 分裂（面积影响 <0.1%）
            merged = unary_union(parts)
            if merged.geom_type == "MultiPolygon":
                merged = merged.buffer(0.05).buffer(-0.05)
            polys = _polys(merged)
            for p in polys:
                # 语境门：环周（12 m）铺装·建筑占比 ≥0.25
                # 或过半落在 garden 园区内
                ring = p.buffer(12.0).difference(p)
                ok = False
                if hard_u is not None and ring.area > 0:
                    if ring.intersection(hard_u).area \
                            / ring.area >= 0.25:
                        ok = True
                if not ok and garden_u is not None:
                    if p.intersection(garden_u).area \
                            >= 0.5 * p.area:
                        ok = True
                if not ok:
                    continue
                out.append(p)
                n_win += 1
                a_win += p.area
        stats["per_window"].append((n_win, a_win))
        stats["n"] += n_win
        stats["area"] += a_win
    # 建格帧 → 引擎 (x, y)：先平移回引擎 e/n 帧再旋转
    polys_xy = []
    for p in out:
        pe = translate(p, xoff=de, yoff=dn)
        polys_xy.append(_to_xy(pe, grid))
    if stats["data_missing"]:
        log("  ⚠ 集成：床体入口——正射数据缺失窗口 "
            f"{len(stats['missing_windows'])} 个，床体候选不完整"
            "（data_missing=True，详见 stats['beds']／run.json "
            "integration_beds）")
    log(f"  集成：床体入口——栽植床候选 {stats['n']} 个/"
        f"{stats['area']:.0f} m²（圆顶北 "
        f"{stats['per_window'][0][0]} 个/"
        f"{stats['per_window'][0][1]:.0f} m²，山顶 "
        f"{stats['per_window'][1][0]} 个/"
        f"{stats['per_window'][1][1]:.0f} m²；无管理证据，"
        f"不落 520、图面无填充）")
    return polys_xy, stats


# ------------------------------------------------------------------
# 汇总入口
# ------------------------------------------------------------------

def apply_all(areas, canopy_draw, grid, buildings_xy, log=print):
    """在 draw_map 之前对最终 areas/canopy_draw 施加集成轮。

    返回 (areas, canopy_draw, stats)。
    """
    stats = {}
    if grid is None:
        log("  集成：无低带格，集成轮整体跳过（如实公告）")
        return areas, canopy_draw, stats
    # 逐步容错：任一子步失败只跳过该子步，已完成子步的
    # 成果保留（首版床体步异常曾把前两步成果整体回滚，
    # 2026-11-25 首渲染实证后改为本结构）。
    try:
        areas, canopy_draw, stats["openings"] = \
            apply_opening_guard(areas, canopy_draw, grid, log=log)
    except Exception as e:
        log(f"  集成：开口护栏跳过（{e}）")
    try:
        areas, canopy_draw, stats["deep_gate"] = \
            apply_deep_grade_gate(areas, canopy_draw, grid, log=log)
    except Exception as e:
        log(f"  集成：深级落位门跳过（{e}）")
    try:
        beds, stats["beds"] = bed_objects(
            grid, areas, buildings_xy, log=log)
        # 床面规整（engine-landing 第二轮）：床体入口
        # 的栅格派生几何（0.5 m 格阶梯边）按面对象矢
        # 量平滑后再落图——黑边走平滑曲线、不呈像素
        # 碎线；平滑自带漂移/面积守卫、不过回退原面。
        try:
            from generalisation import _smooth_one_poly
            _sm = []
            for p in beds:
                q = _smooth_one_poly(p, 0.8, 2.0)
                _sm.append(q if q is not None
                           and not q.is_empty else p)
            beds = _sm
        except Exception:
            pass
        for p in beds:
            areas.append(("planting_bed", p))
    except Exception as e:
        log(f"  集成：床体入口跳过（{e}）")
    return areas, canopy_draw, stats
