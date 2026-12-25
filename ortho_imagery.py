"""正射影像双源核证（v6.51，Lijian 2026-11-18 批准接入）。

Esri World Imagery z19 瓦片（0.195 m/px）在本机自动拼接、磁盘
缓存，按帧地理配准。只提供两路证据（实验裁决
reference/ortho-dual-source-experiment-2026-11-18.md）：

1. 铺装度 paved_fraction —— 平面验收的第二证人：DTM 平面候选
   影像铺装 ≥0.5 可落图、≈0 降为实勘项；道路只能证有不能证无，
   不用影像否定道路。
2. 台面候选的影像置信标记 —— 只进实勘包备注，不作落图门。

冠层覆盖在居住区与 LiDAR 一致性好（KEW MAE 0.11），公园密林
弱（QE MAE 0.31，秋季影像饱和）——canopy_fraction 仅作参考量，
绝不参与植被定级（覆盖≠可跑性，植被系统 v1.6）。

任何失败（无网、瓦片缺失）返回 None，调用方回退纯 DTM 口径。
环境变量 ORIMAP_ORTHO=0 关闭；ORIMAP_ORTHO_CACHE 改缓存目录。
"""

import json
import math
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

Z = 19
TILE_URL = ("https://server.arcgisonline.com/ArcGIS/rest/services/"
            "World_Imagery/MapServer/tile/{z}/{y}/{x}")
_UA = {"User-Agent": "Mozilla/5.0"}


def _repair_geom(geom):
    """无效几何修复为有效多边形几何（失败返回原几何）。

    501 丢失根因（2026-12-24）：铺装斑块提取的 web_u/
    drawn_u 并集含无效面时，单个连通域的 intersection/
    difference 抛 TopologyException，旧实现整段 try 包住
    全循环、一域失败 57 处斑块全丢且只公告「跳过」。
    通用守则：一面无效不得陪葬整道工序——操作数先修复，
    运算失败逐域隔离重试（见 paved_patches）。"""
    if geom is None or geom.is_empty or geom.is_valid:
        return geom
    try:
        from shapely import make_valid
        fixed = make_valid(geom)
        if fixed is not None and not fixed.is_empty \
                and fixed.is_valid:
            return fixed
    except Exception:
        pass
    try:
        fixed = geom.buffer(0)
        if fixed is not None and not fixed.is_empty:
            return fixed
    except Exception:
        pass
    return geom


def _safe_geom_op(op, a, b):
    """intersection/difference：修复操作数后运算，拓扑
    异常时以 1 mm 精度重试；仍失败返回 None（调用方
    只跳过该连通域，不整段放弃）。"""
    a2, b2 = _repair_geom(a), _repair_geom(b)
    if a2 is None or a2.is_empty:
        return None
    if b2 is None or b2.is_empty:
        return a2 if op == "difference" else None
    try:
        return getattr(a2, op)(b2)
    except Exception:
        try:
            from shapely import set_precision
            return getattr(set_precision(a2, 0.001), op)(
                set_precision(b2, 0.001))
        except Exception:
            return None


def _tile_xy(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    latr = math.radians(lat)
    y = int((1.0 - math.log(math.tan(latr) + 1 / math.cos(latr))
             / math.pi) / 2.0 * n)
    return x, y


def _px_of(lat, lon, meta):
    n = 2.0 ** meta["z"]
    px = (lon + 180.0) / 360.0 * n * 256 - meta["xa"] * 256
    latr = math.radians(lat)
    py = ((1.0 - math.log(math.tan(latr) + 1 / math.cos(latr))
           / math.pi) / 2.0 * n * 256 - meta["ya"] * 256)
    return px, py


def _latlon_of(px, py, meta):
    """_px_of 的逆：拼接图像素 → (lat, lon)。"""
    n = 2.0 ** meta["z"]
    lon = (px + meta["xa"] * 256) / (n * 256) * 360.0 - 180.0
    y = (py + meta["ya"] * 256) / (n * 256)
    lat = math.degrees(math.atan(
        math.sinh(math.pi * (1.0 - 2.0 * y))))
    return lat, lon


def _fetch_tile(args):
    tx, ty = args
    url = TILE_URL.format(z=Z, y=ty, x=tx)
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        import io
        return tx, ty, Image.open(io.BytesIO(r.read())).convert("RGB")


class OrthoImagery:
    """一帧的正射影像（拼接+分类惰性计算）。"""

    def __init__(self, proj, half_w, half_h, log=print):
        self.proj = proj
        self.log = log
        self.ok = False
        self.missing_reason = None
        self._paved = None
        self._veg = None
        if os.environ.get("ORIMAP_ORTHO", "1") == "0":
            self.missing_reason = "已由 ORIMAP_ORTHO=0 关闭"
            return
        try:
            self._build(proj, half_w, half_h)
            self.ok = True
            self.missing_reason = None
        except Exception as e:
            self.missing_reason = str(e)
            log(f"  影像：缺正射，影像类判读未做（{e}），"
                f"回退纯 DTM 口径")

    # ---- 拼接与缓存 ----
    def _cache_dir(self):
        d = os.environ.get("ORIMAP_ORTHO_CACHE")
        if d:
            return Path(d)
        return Path(__file__).parent / ".ortho-cache"

    def _build(self, proj, half_w, half_h):
        # 帧四角 lat/lon（外扩 40 m）
        lats, lons = [], []
        for x in (-half_w - 40, half_w + 40):
            for y in (-half_h - 40, half_h + 40):
                la, lo = proj.inverse(x, y)
                lats.append(la)
                lons.append(lo)
        lat0, lat1 = min(lats), max(lats)
        lon0, lon1 = min(lons), max(lons)
        xa, ya = _tile_xy(lat1, lon0, Z)
        xb, yb = _tile_xy(lat0, lon1, Z)
        key = f"z{Z}-{xa}-{ya}-{xb}-{yb}"
        cdir = self._cache_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        png, js = cdir / f"{key}.png", cdir / f"{key}.json"
        import tile_service
        pairs = [("esri-z19", tile_service.esri_tile_id(tx, ty))
                 for ty in range(ya, yb + 1)
                 for tx in range(xa, xb + 1)]
        coords = [(tx, ty) for ty in range(ya, yb + 1)
                  for tx in range(xa, xb + 1)]

        def _tiles_complete():
            for (tx, ty) in coords:
                p = tile_service.esri_tile_path(Z, tx, ty)
                if not p.exists():
                    return False
                try:
                    _im = Image.open(p)
                    _im.load()
                except Exception:
                    return False
            return True

        mosaic_exists = png.exists() and js.exists()
        stored_meta = None
        if mosaic_exists:
            try:
                stored_meta = json.loads(js.read_text())
            except Exception:
                stored_meta = None
                mosaic_exists = False

        # 旧镶嵌完整性守卫（2026-12-20）：分瓦片不齐时
        # 旧镶嵌可能是残缺拼接（QE 实测 27/483 瓦片拼的
        # 镶嵌 94% 纯黑，却被「照旧命中」永久接受，Esri
        # 夏季草坪补证静默失效——处理中丢失）。黑占比
        # >50% 的旧镶嵌不命中，落到下方下载缺失瓦片重
        # 建；下载全失败时按既有口径大声失败，不静默用
        # 残图冒充影像证据。
        _mosaic_black_frac = None
        if mosaic_exists and not _tiles_complete():
            try:
                _chk = Image.open(png).convert("RGB")
                _chk.load()
                _arr = np.asarray(_chk)
                _mosaic_black_frac = float(
                    (_arr.sum(axis=2) == 0).mean())
            except Exception:
                _mosaic_black_frac = None
            if _mosaic_black_frac is not None \
                    and _mosaic_black_frac > 0.5:
                self.log(
                    f"  影像：⚠ 旧镶嵌 {key} 黑占比 "
                    f"{_mosaic_black_frac:.0%}（残缺拼接），"
                    f"不命中——下载缺失瓦片重建")
                mosaic_exists = False
        # 旧镶嵌：分瓦片缓存不齐 → 登记镶嵌本身后照旧命中
        if mosaic_exists and not _tiles_complete():
            try:
                tile_service.register_file(
                    "esri-z19-mosaic", key, png,
                    source=tile_service.ESRI_SOURCE, url=None,
                    origin="local-archive", log=self.log)
            except Exception as e:
                self.log(f"  影像：旧镶嵌登记失败（{e}），仍照旧命中")
            self.meta = stored_meta
            self.img = Image.open(png)
            self.img.load()
            self.log(f"  影像：命中缓存 {key}（{self.img.size[0]}×"
                     f"{self.img.size[1]}，分瓦片缓存不齐，"
                     f"已登记旧镶嵌）")
            return

        # 统一瓦片链：后台下载缺失瓦片 + 等待（进度经 self.log）
        job = tile_service.TileJob.ensure_esri_async(
            xa, ya, xb, yb, log=self.log)
        job.wait()
        res = job.result or {}
        downloaded = int(res.get("downloaded", 0))
        hits = int(res.get("hits", 0))
        failed = res.get("failed") or []
        if failed and (downloaded + hits) == 0:
            raise RuntimeError(
                "缺正射：Esri 瓦片下载失败（无网/源无响应），"
                "影像类判读（铺装旁证/平面内岛/铺装斑块）未做"
                f"（失败 {len(failed)}/{res.get('total', 0)}："
                f"{failed[0][2] if failed else ''}）")
        if failed:
            self.log(f"  影像：⚠ {len(failed)} 块瓦片下载失败，"
                     f"缺失处以空瓦片拼镶嵌：{failed[:3]}")

        fingerprint = tile_service.tiles_fingerprint(pairs)

        # 镶嵌缓存命中 + fingerprint 校验
        if mosaic_exists and stored_meta is not None:
            old_fp = stored_meta.get("tiles_fingerprint")
            if old_fp is not None and old_fp == fingerprint:
                self.meta = stored_meta
                self.img = Image.open(png)
                self.img.load()
                self.log(
                    f"  影像：命中缓存 {key}（{self.img.size[0]}×"
                    f"{self.img.size[1]}；新下载 {downloaded} 块／"
                    f"缓存命中 {hits} 块）")
                return
            if old_fp is not None and old_fp != fingerprint:
                self.log("  影像：⚠ 影像已变，重建镶嵌 "
                         f"{key}（fingerprint 不一致）")
            # old_fp 为 None（旧格式 json）但瓦片齐备：重建以补登记

        W, H = (xb - xa + 1) * 256, (yb - ya + 1) * 256
        img = Image.new("RGB", (W, H))
        done = 0
        for (tx, ty) in coords:
            p = tile_service.esri_tile_path(Z, tx, ty)
            if p.exists():
                try:
                    tile = Image.open(p).convert("RGB")
                    tile.load()
                    img.paste(tile, ((tx - xa) * 256,
                                     (ty - ya) * 256))
                    done += 1
                except Exception:
                    pass
        self.meta = {"z": Z, "xa": xa, "ya": ya, "xb": xb, "yb": yb,
                     "width_px": W, "height_px": H,
                     "tiles_fingerprint": fingerprint}
        img.save(png)
        js.write_text(json.dumps(self.meta))
        self.img = img
        self.log(f"  影像：Esri z19 拼接完成 {W}×{H}（{done} 瓦片，"
                 f"新下载 {downloaded} 块／缓存命中 {hits} 块，"
                 f"已缓存 {key}）")

    # ---- 分类（与实验同口径） ----
    def _classify(self):
        if self._paved is not None:
            return
        im = np.asarray(self.img).astype(np.int16)
        R, G, B = im[:, :, 0], im[:, :, 1], im[:, :, 2]
        bright = (R + G + B) / 3.0
        mx = np.maximum(np.maximum(R, G), B)
        mn = np.minimum(np.minimum(R, G), B)
        exg = 2 * G - R - B
        veg = (exg > 8) & (G >= R)
        self._paved = (bright > 105) & ((mx - mn) < 28) & (~veg)
        self._veg_dark = veg & (bright < 105)
        self._veg = veg

    # ---- 面内分数 ----
    def _fraction(self, poly_xy, mask_attr):
        """poly_xy: 引擎图面坐标的 shapely 面；返回掩膜内占比。"""
        if not self.ok:
            return None
        self._classify()
        mask_full = getattr(self, mask_attr)
        H, W = mask_full.shape
        pts = []
        for x, y in poly_xy.exterior.coords:
            la, lo = self.proj.inverse(float(x), float(y))
            pts.append(_px_of(la, lo, self.meta))
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        xa, xb = int(max(0, min(xs))), int(min(W, max(xs) + 1))
        ya, yb = int(max(0, min(ys))), int(min(H, max(ys) + 1))
        if xb - xa < 2 or yb - ya < 2:
            return None
        m = Image.new("1", (xb - xa, yb - ya), 0)
        ImageDraw.Draw(m).polygon(
            [(px - xa, py - ya) for px, py in pts], fill=1)
        m = np.asarray(m, dtype=bool)
        if m.sum() < 20:
            return None
        return float(mask_full[ya:yb, xa:xb][m].mean())

    def path_transect(self, coords):
        """步道正射横断面（v6.68 patch1/2 修订，Lijian
        2026-12-17/18：未标宽度用映射估算、林地未知步道
        按露出来的部分确认）。沿线每 ~4 m 取样，垂直剖面
        ±3 m：中心非植被＝露段；露段中心铺装掩膜→paved、
        土色/裸地→unpaved；宽度＝中心连续非植被带宽。
        返回 dict 或 None（影像不可用/样本太少）。阴影与
        冠下样本不计露段，不以遮挡冒充证据。"""
        if not self.ok or not coords or len(coords) < 2:
            return None
        try:
            from shapely.geometry import LineString
            line = LineString(coords)
            if line.length < 6.0:
                return None
            self._classify()
            im = np.asarray(self.img).astype(np.int16)
            R, G, B = im[:, :, 0], im[:, :, 1], im[:, :, 2]
            bright = (R + G + B) / 3.0
            soil = (R > G) & (G > B) & ((R - B) > 30) \
                & (bright > 60) & (bright < 185)
            bare = soil | ((bright > 70) & ~self._veg)
            H, W = bright.shape
            # 局部像素/米（帧心附近线性近似足够横断面）
            la0, lo0 = self.proj.inverse(0.0, 0.0)
            la1, lo1 = self.proj.inverse(100.0, 0.0)
            px0 = _px_of(la0, lo0, self.meta)
            px1 = _px_of(la1, lo1, self.meta)
            ppm = max(0.5, abs(px1[0] - px0[0]) / 100.0)
            n = max(3, min(60, int(line.length // 4.0)))
            widths, exposed, paved_c, soil_c = [], 0, 0, 0
            for i in range(n):
                d = (i + 0.5) * line.length / n
                p = line.interpolate(d)
                p2 = line.interpolate(min(line.length, d + 2.0))
                dx, dy = p2.x - p.x, p2.y - p.y
                L = (dx * dx + dy * dy) ** 0.5 or 1.0
                nx, ny = -dy / L, dx / L
                prof = []
                for off in np.arange(-3.0, 3.01, 0.25):
                    x, y = p.x + nx * off, p.y + ny * off
                    la, lo = self.proj.inverse(float(x), float(y))
                    cx, cy = _px_of(la, lo, self.meta)
                    ix, iy = int(round(cx)), int(round(cy))
                    if not (0 <= ix < W and 0 <= iy < H):
                        prof.append(None)
                        continue
                    prof.append((bool(self._veg[iy, ix]),
                                 bool(self._paved[iy, ix]),
                                 bool(soil[iy, ix]),
                                 bool(bare[iy, ix]),
                                 float(bright[iy, ix])))
                c = prof[len(prof) // 2]
                if c is None or c[0] or c[4] < 45:
                    continue  # 冠下/阴影：不露，不作证据
                exposed += 1
                if c[1]:
                    paved_c += 1
                elif c[2]:
                    soil_c += 1
                # 中心连续非植被带宽
                mid = len(prof) // 2
                lo_i = mid
                while lo_i > 0 and prof[lo_i - 1] \
                        and not prof[lo_i - 1][0]:
                    lo_i -= 1
                hi_i = mid
                while hi_i < len(prof) - 1 and prof[hi_i + 1] \
                        and not prof[hi_i + 1][0]:
                    hi_i += 1
                widths.append((hi_i - lo_i + 1) * 0.25)
            if exposed < 2:
                return {"exposed_frac": exposed / n,
                        "width_m": None, "surface": None,
                        "samples": n, "exposed": exposed}
            surf = None
            if paved_c >= max(2, 0.6 * exposed):
                surf = "paved"
            elif soil_c >= max(2, 0.5 * exposed):
                surf = "unpaved"
            return {"exposed_frac": exposed / n,
                    "width_m": float(np.median(widths))
                    if widths else None,
                    "surface": surf, "samples": n,
                    "exposed": exposed,
                    "paved_frac": paved_c / exposed,
                    "soil_frac": soil_c / exposed}
        except Exception:
            return None

    def paved_fraction(self, poly_xy):
        return self._fraction(poly_xy, "_paved")

    def interior_islands(self, plane_xy, min_area=25.0,
                         rim_m=4.0):
        """分窗包装（修复批 2，2026-11-19）：整面单窗
        时影像掩膜借床带/树线连通全场（喷泉场三岛在
        39371 m² 山顶合并面上被连成巨块误杀，调试定
        案）——平面包围盒任一维 >150 m 时按 120 m 网
        格切子面逐窗提取，结果拼接（跨格岛在格界相接
        成两片，视觉无缝）。"""
        try:
            minx, miny, maxx, maxy = plane_xy.bounds
        except Exception:
            return self._interior_islands_one(
                plane_xy, min_area, rim_m)
        if maxx - minx <= 150 and maxy - miny <= 150:
            return self._interior_islands_one(
                plane_xy, min_area, rim_m)
        from shapely.geometry import box as _box
        out = []
        x = minx
        while x < maxx:
            y = miny
            while y < maxy:
                cell = _box(x, y, x + 120.0, y + 120.0)
                try:
                    sub = plane_xy.intersection(cell)
                except Exception:
                    sub = None
                if sub is not None and not sub.is_empty \
                        and sub.area >= 400:
                    parts = list(sub.geoms) \
                        if hasattr(sub, "geoms") else [sub]
                    for part in parts:
                        if part.geom_type == "Polygon" \
                                and part.area >= 400:
                            out.extend(
                                self._interior_islands_one(
                                    part, min_area, rim_m))
                y += 120.0
            x += 120.0
        return out

    def _interior_islands_one(self, plane_xy, min_area=25.0,
                              rim_m=4.0):
        """平面内非铺装岛提取（v6.54 临摹三轮，Lijian
        「广场上地貌消失」）：OSM 把广场记成一整片沥青
        面、花坛/草坪岛不在数据里，融合后全被平面吞掉；
        成图的床带/岛屿在卫星影像上清晰可辨——在平面
        （外扩 rim_m）范围内取影像植被∪土色掩膜的连通
        域，≥min_area 且主体在平面内的成岛返回。
        返回 [(poly_xy, kind_hint, mean_bright)]：
        kind_hint 亮绿草坪→"park"、其余→"garden"。
        影像口径的已知边界（双源实验）：只能证有、
        影子/深色铺装可能误报，故调用方须把岛记入
        实勘清单核验，本函数只负责提取。"""
        if not self.ok:
            return []
        try:
            from scipy import ndimage as _ndi
            from shapely.geometry import Polygon as _Poly
            from shapely.ops import unary_union as _uu
            self._classify()
            im = np.asarray(self.img).astype(np.int16)
            R, G, B = im[:, :, 0], im[:, :, 1], im[:, :, 2]
            bright = (R + G + B) / 3.0
            mx = np.maximum(np.maximum(R, G), B)
            mn = np.minimum(np.minimum(R, G), B)
            # 土色（覆土/花坛床面）：红>绿>蓝、有饱和、
            # 中等亮度——与灰铺装（低饱和）分开
            soil = (R > G) & (G > B) & ((R - B) > 35) \
                & (bright > 70) & (bright < 175)
            # 岛专用严口径植被（临摹三轮定案，喷泉场实
            # 测）：通用 _veg（ExG>8）在喷泉场全军覆没
            # ——星形纹铺装的灰绿面板 G 微超 R、秋季长
            # 影又暗又绿，整场连成一个大连通域、三块草
            # 岛全被吞进巨块后被重叠过滤误杀。岛提取改
            # 用强绿优势（ExG>18 且 G−R>8）＋亮度下限
            # 70（_shadow 压暗的伪绿出局），三岛实测可
            # 分离；_classify 本体不动（平面第二证人另
            # 有标定口径）。
            exg = 2 * G - R - B
            veg_isl = (exg > 18) & ((G - R) > 8) \
                & (bright >= 70)
            island_mask_full = veg_isl | soil
            H, W = island_mask_full.shape
            outer = plane_xy.buffer(rim_m)
            pts = []
            for x, y in outer.exterior.coords:
                la, lo = self.proj.inverse(float(x), float(y))
                pts.append(_px_of(la, lo, self.meta))
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            xa, xb = int(max(0, min(xs))), \
                int(min(W, max(xs) + 1))
            ya, yb = int(max(0, min(ys))), \
                int(min(H, max(ys) + 1))
            if xb - xa < 8 or yb - ya < 8:
                return []
            m = Image.new("1", (xb - xa, yb - ya), 0)
            ImageDraw.Draw(m).polygon(
                [(px - xa, py - ya) for px, py in pts], fill=1)
            win_plane = np.asarray(m, dtype=bool)
            win = island_mask_full[ya:yb, xa:xb] & win_plane
            win = _ndi.binary_closing(win, np.ones((3, 3)),
                                      iterations=1)
            win = _ndi.binary_opening(win, np.ones((3, 3)),
                                      iterations=1)
            lab, n = _ndi.label(win)
            if n == 0:
                return []
            # 平面本体（未外扩）掩膜——主体判定用
            pts0 = []
            for x, y in plane_xy.exterior.coords:
                la, lo = self.proj.inverse(float(x), float(y))
                pts0.append(_px_of(la, lo, self.meta))
            m0 = Image.new("1", (xb - xa, yb - ya), 0)
            ImageDraw.Draw(m0).polygon(
                [(px - xa, py - ya) for px, py in pts0],
                fill=1)
            win_plane0 = np.asarray(m0, dtype=bool)
            from matplotlib.figure import Figure as _Fig
            out = []
            for i in range(1, n + 1):
                comp = lab == i
                cnt = int(comp.sum())
                if cnt < 40:
                    continue
                inside = float((comp & win_plane0).sum()) \
                    / cnt
                if inside < 0.5:
                    continue
                fig = _Fig()
                ax = fig.add_subplot(111)
                cs = ax.contour(comp.astype(float),
                                levels=[0.5])
                paths = [p for p in cs.get_paths()
                         if len(p.vertices) >= 8]
                if not paths:
                    continue
                path = max(paths,
                           key=lambda p: len(p.vertices))
                verts = path.vertices
                xy = []
                for vx, vy in verts:
                    la, lo = _latlon_of(vx + xa, vy + ya,
                                        self.meta)
                    xy.append(self.proj(la, lo))
                if len(xy) < 4:
                    continue
                try:
                    poly = _Poly(xy)
                    if not poly.is_valid:
                        poly = poly.buffer(0)
                except Exception:
                    continue
                if poly.is_empty or poly.area < min_area:
                    continue
                mb = float(bright[ya:yb, xa:xb][comp].mean())
                mg = float(G[ya:yb, xa:xb][comp].mean())
                hint = "park" if (mb > 118 and mg > 95) \
                    else "garden"
                out.append((poly, hint, mb))
            return out
        except Exception as e:
            self.log(f"  影像：平面内岛提取跳过（{e}）")
            return []

    def canopy_fraction(self, poly_xy):
        """冠层（暗绿）覆盖占比——仅参考，不参与定级。"""
        return self._fraction(poly_xy, "_veg_dark")

    def veg_fraction(self, poly_xy):
        """植被（ExG 口径）覆盖占比。"""
        return self._fraction(poly_xy, "_veg")

    def paved_patches(self, web_u, drawn_u, min_area=30.0):
        """全图硬表面斑块提取（修复批 2026-11-19，圈注取
        证定案）：路径交汇面、加宽面、圆盘平台这类面多
        边形在 OSM 只有中心线、任何矢量源都没有面——
        只能从影像提。硬表面 = 铺装 ∪ 压实土（土路交汇
        口/加宽段是压实土面，铺装分类器测不到——土丘土
        路交汇口取证实测；土色口径同岛提取）。在掩膜 2
        倍降采样上取连通域，≥min_area 且主体贴路网/平
        面网（web_u，调用方已外扩）者保留；扣除已落图
        铺装与园艺面（drawn_u，调用方并入）后返回剩余
        面 [poly]。影像口径边界同岛提取：只能证有、秋
        季树影区漏检，调用方须记入实勘清单。"""
        if not self.ok:
            return []
        try:
            from scipy import ndimage as _ndi
            from shapely.geometry import Polygon as _Poly
            self._classify()
            im = np.asarray(self.img).astype(np.int16)
            R, G, B = im[:, :, 0], im[:, :, 1], im[:, :, 2]
            bright = (R + G + B) / 3.0
            soil = (R > G) & (G > B) & ((R - B) > 35) \
                & (bright > 70) & (bright < 175)
            m = self._paved | soil
            del im, R, G, B, bright, soil
            h2, w2 = m.shape[0] // 2 * 2, m.shape[1] // 2 * 2
            ds = m[:h2, :w2].reshape(h2 // 2, 2, w2 // 2, 2) \
                .mean(axis=(1, 3)) > 0.5
            ds = _ndi.binary_closing(ds, np.ones((3, 3)),
                                     iterations=1)
            ds = _ndi.binary_opening(ds, np.ones((3, 3)),
                                     iterations=1)
            la0, lo0 = _latlon_of(100, 100, self.meta)
            la1, lo1 = _latlon_of(110, 100, self.meta)
            _p0 = self.proj(la0, lo0)
            _p1 = self.proj(la1, lo1)
            mpp = (( _p1[0] - _p0[0]) ** 2
                   + (_p1[1] - _p0[1]) ** 2) ** 0.5 / 10.0
            px_area = (2.0 * mpp) ** 2
            min_px = max(40, int(min_area / px_area))
            lab, n = _ndi.label(ds)
            if n == 0:
                return []
            from matplotlib.figure import Figure as _Fig
            # 操作数先修复：一面无效不得陪葬整道工序
            # （501 丢失根因 2026-12-24，见 _repair_geom）。
            web_u = _repair_geom(web_u)
            drawn_u = _repair_geom(drawn_u)
            out = []
            skipped = 0
            objs = _ndi.find_objects(lab)
            for i in range(1, n + 1):
                sl = objs[i - 1]
                if sl is None:
                    continue
                comp = lab[sl] == i
                cnt = int(comp.sum())
                if cnt < min_px:
                    continue
                fig = _Fig()
                ax = fig.add_subplot(111)
                cs = ax.contour(comp.astype(float),
                                levels=[0.5])
                paths = [p for p in cs.get_paths()
                         if len(p.vertices) >= 8]
                if not paths:
                    continue
                path = max(paths,
                           key=lambda p: len(p.vertices))
                xy = []
                for vx, vy in path.vertices:
                    la, lo = _latlon_of(
                        (vx + sl[1].start) * 2.0,
                        (vy + sl[0].start) * 2.0, self.meta)
                    xy.append(self.proj(la, lo))
                if len(xy) < 4:
                    continue
                try:
                    poly = _Poly(xy)
                    if not poly.is_valid:
                        poly = poly.buffer(0)
                except Exception:
                    continue
                if poly.is_empty or poly.area < min_area:
                    continue
                # 逐连通域隔离：拓扑异常只跳过该域并计数
                # 公告，其余斑块照常提取（旧实现整段放弃，
                # 57 处全丢，501 丢失根因 2026-12-24）。
                try:
                    if web_u is not None:
                        inter = _safe_geom_op(
                            "intersection", poly, web_u)
                        if inter is None:
                            skipped += 1
                            continue
                        if inter.area < 0.5 * poly.area:
                            continue
                    rem = poly if drawn_u is None else \
                        _safe_geom_op("difference", poly,
                                      drawn_u)
                    if rem is None:
                        skipped += 1
                        continue
                except Exception:
                    skipped += 1
                    continue
                if rem.is_empty:
                    continue
                parts = list(rem.geoms) \
                    if hasattr(rem, "geoms") else [rem]
                for part in parts:
                    if part.geom_type == "Polygon" \
                            and part.area >= min_area:
                        out.append(part)
            if skipped:
                self.log(
                    f"  影像：⚠ 铺装斑块提取跳过 {skipped} 个"
                    f"连通域（拓扑异常逐域隔离，其余 "
                    f"{len(out)} 处照常提取）")
            return out
        except Exception as e:
            self.log(f"  影像：铺装斑块提取跳过（{e}）")
            return []
