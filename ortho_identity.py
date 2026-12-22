# -*- coding: utf-8 -*-
"""建成区正射身份层（engine-landing 第四轮，2026-11-26）。

Lijian 2026-11-26 22:54：「通过正射，应该能辨别停车场和
蓝圈内的地物地貌。」——建成区复合体（广场/停车场/建筑群
等硬面簇）内部，OSM 只给一整片铺装面，内部草坪岛、栽植
带、植被坡面不在数据里、被平面吞掉。本模块用正射影像
（首选 City of Vancouver 2022 正射 GeoTIFF，本地数据集；
缺失时 Esri z19 旁证）在引擎内辨识地面身份并落界成面：

- 草坪（亮绿、低纹理）→ kind "park" 面；
- 栽植带（裸土色，或平面内的粗糙深绿灌木床）→
  kind "planting_bed" 面（进引擎床体/520 管线）；
- 植被地面（平面外的深绿/粗糙植被：灌木坡、林缘地面）
  → kind "green_ground" 面——只作地面身份输入：阻断判
  级链的草坪默认（NONLAWN），由低带证据判级；本身不
  直接定级、不冒充判级结果。

停车场内部不落任何绿面（2026-11-26 16:50 定案：场内
分隔带是平面）；停车场只做铺装确认统计。

停车场细节（同模块 parking_detail）：Esri z19 上提取
分隔带条（正射岛：深绿/裸土、成条）轮廓线 + 排线短划
（分隔带行旁车道内白色顶帽剖面峰值，规则间距门控；
不够格整行不画）——替代冠层环在场内的粗 blob 轮廓。

数据源缺失（CoV 瓦片与 Esri 都不可用）时 ok=False，
调用方大声跳过并保留原画法，绝不静默降级。
"""
import hashlib
import json
import os

import numpy as np
from scipy import ndimage

# 分类代号
UNK, PAVED, LAWN, VEGD, SOIL, WATER = 0, 1, 2, 3, 4, 5

_TILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "datasets", "cov-ortho-2022", "geotiff")
_CACHE_DIR = os.environ.get("ORIMAP_GRID_CACHE_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "datasets", "cov-ortho-2022", "grid-cache")  # v668 fix: cache out of PR
_TILE_CRS = "EPSG:3157"  # BC Albers（CoV 2022 瓦片实测）


def _classify_rgb(R, G, B):
    """与 QE 实测同口径的正射分类（CoV 落叶期影像）。"""
    R = R.astype(np.int16)
    G = G.astype(np.int16)
    B = B.astype(np.int16)
    bright = (R + G + B) / 3.0
    mx = np.maximum(np.maximum(R, G), B)
    mn = np.minimum(np.minimum(R, G), B)
    exg = 2 * G - R - B
    bf = bright.astype(np.float32)
    var = ndimage.uniform_filter(bf * bf, 5) - \
        ndimage.uniform_filter(bf, 5) ** 2
    std5 = np.sqrt(np.maximum(var, 0))
    veg = (exg > 10) & (G >= R)
    cls = np.zeros(R.shape, np.uint8)
    cls[(bright > 95) & ((mx - mn) < 30) & (~veg)] = PAVED
    lawn = veg & (bright >= 95) & (std5 <= 14)
    cls[veg & ~lawn] = VEGD
    cls[lawn] = LAWN
    soil = (~veg) & (R > G) & (G > B) & ((R - B) > 35) & \
        (bright > 70) & (bright < 175)
    cls[soil] = SOIL
    cls[(B >= R) & (B >= G) & ((mx - mn) >= 15) & (bright > 50)] = WATER
    return cls, std5


class OrthoIdentity:
    """帧级正射身份格（1 m，EPSG:3157 对齐）＋落界成面。

    正射获取通用回退链（2026-12-21，v6.70）：本地 CoV tif
    → 随包预计算身份格（grid-cache，按帧覆盖匹配＋清单
    SHA 校验，1 m RGB 约 6 MB/帧，替代 677 MB tif 随包）
    → City of Vancouver 官方 ArcGIS REST 2022 正射瓦片
    （tiles.arcgis.com Orthophotos_2022，LOD11-21，z19
    0.30 m/px 取样入 1 m 格，Export Tiles Allowed，
    OGL-Vancouver 署名 City of Vancouver）→ Esri z19
    → CoV 门户下载（403 时具名失败）。
    全链失败记 LAST_STATUS，交付门具名 FAIL，不静默跳过。
    旧签名把瓦片清单编进缓存签名：无 tif 时随包格签名
    永不匹配、整层陪葬——处理中丢失，本轮修复。
    """

    LAST = None
    LAST_STATUS = {"ok": False, "source": None,
                   "known_frac": None, "failure": "not run"}

    def __init__(self, proj, half_w, half_h, log=print, esri=None):
        OrthoIdentity.LAST = None  # v668: no cross-run stale grid
        self.ok = False
        self.tile_errors = []
        self.known_frac = None
        self.log = log
        self.proj = proj
        self._esri = esri
        self._esri_lawn_cache = None
        self._esri_cls_cache = None
        try:
            self._build(proj, half_w, half_h, esri)
        except Exception as e:  # 数据不可用：大声失败＋入账
            log(f"  正射身份层：⚠ 初始化失败（{e}），本轮跳过；"
                "交付门将具名 FAIL。补救：把 CoV 2022 正射 tif "
                "放入 datasets/cov-ortho-2022/geotiff/，或联网后"
                "重跑（Esri/CoV 下载），或为该帧预计算身份格"
                "放入 datasets/cov-ortho-2022/grid-cache/")
            self.ok = False
            OrthoIdentity.LAST_STATUS = {
                "ok": False, "source": None, "known_frac": 0.0,
                "failure": str(e)[:300]}

    def _esri_cls(self):
        """Esri 夏季影像同格分类（缓存）；不可用返回 None。
        草坪补证与 green_ground 夏照佐证共用同一夏照读数
        （2026-12-20 合并轮自 lawn-priority 支线嫁接）。"""
        cache = getattr(self, "_esri_cls_cache", None)
        if cache is not None:
            return cache
        esri = self._esri
        if esri is None or getattr(esri, "img", None) is None:
            return None
        try:
            H, W = self.cls.shape
            gx = self.x0 + np.arange(W) + 0.5
            gy = self.y1 - np.arange(H) - 0.5
            XX, YY = np.meshgrid(gx, gy)
            pts = np.stack([XX.ravel(), YY.ravel()], 1)
            rgb = self._sample_esri(pts, esri)
            if rgb is None:
                self.log("  正射身份层：⚠ Esri 夏季影像"
                         "无可用采样（影像残缺/缺失），"
                         "夏照证据不可用")
                return None
            cls_e, _ = _classify_rgb(
                rgb[:, 0].reshape(H, W), rgb[:, 1].reshape(H, W),
                rgb[:, 2].reshape(H, W))
            self._esri_cls_cache = cls_e
            return cls_e
        except Exception as _ece:
            self.log(f"  正射身份层：⚠ Esri 夏季影像分类"
                     f"失效（{_ece}），夏照证据不可用")
            return None

    def _esri_lawn_mask(self):
        """Esri 夏季影像草坪证据（同格）：CoV 2022 是
        落叶季，草坪欠检（第四轮实测 park 仅 560 m²）；
        Esri 夏季影像上草坪＝亮绿＋低纹理，与 _classify_
        rgb 同口径判 LAWN。双源分工：CoV 定界（1 m 格、
        几何准），Esri 补季相（只补草坪一类、且 CoV 判
        VEGD 处不覆盖——落叶季的深绿是常绿灌木/林地，
        夏季同处读绿不作草坪）。不可用返回 None。"""
        if self._esri_lawn_cache is not None:
            return self._esri_lawn_cache
        cls_e = self._esri_cls()
        if cls_e is None:
            return None
        self._esri_lawn_cache = (cls_e == LAWN)
        return self._esri_lawn_cache

    # ---------- 格构建 ----------
    def _cache_valid(self, cache, sig):
        if not os.path.exists(cache): return False
        try:
            z=np.load(cache)
            if "sig" not in z.files or str(z["sig"])!=sig:
                self.log("  正射身份层：格缓存无签名/不符，重建"); return False
            return True
        except Exception as e:
            self.log(f"  正射身份层：格缓存损坏（{e}），重建"); return False


    def _shipped_grid(self, x0, y0, x1, y1):
        """随包预计算身份格：扫 grid-cache 全部 npz，凡范围
        完整覆盖请求帧（EPSG:3157，1 m）者裁剪使用；清单
        MANIFEST.json 在场时逐文件 SHA-256 校验，不符跳过
        并公告。返回 (R,G,B,src) 或 None。通用机制：任何
        区域只要预计算格随包/入缓存即可离线工作。"""
        import glob as _glob
        manifest = {}
        _mp = os.path.join(_CACHE_DIR, "MANIFEST.json")
        if os.path.exists(_mp):
            try:
                manifest = {e["file"]: e for e in
                            json.load(open(_mp)).get("grids", [])}
            except Exception as e:
                self.log(f"  正射身份层：⚠ 身份格清单损坏（{e}），"
                         "按无清单校验继续")
        best = None
        for path in sorted(_glob.glob(os.path.join(_CACHE_DIR,
                                                   "*.npz"))):
            name = os.path.basename(path)
            ent = manifest.get(name)
            if manifest and ent is None:
                continue
            if ent and ent.get("sha256"):
                h = hashlib.sha256()
                with open(path, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                if h.hexdigest() != ent["sha256"]:
                    self.log(f"  正射身份层：⚠ 随包身份格 {name} "
                             "SHA 校验不符，跳过")
                    continue
            try:
                z = np.load(path)
                R, G, B = z["R"], z["G"], z["B"]
                gx0, gy1 = float(z["x0"]), float(z["y1"])
                src = str(z["src"]) if "src" in z.files else "grid"
            except Exception as e:
                self.log(f"  正射身份层：⚠ 随包身份格 {name} "
                         f"不可读（{e}），跳过")
                continue
            H, W = R.shape
            if gx0 <= x0 and gy1 >= y1 and \
                    gx0 + W >= x1 and gy1 - H <= y0:
                c0, c1 = int(x0 - gx0), int(x1 - gx0)
                r0, r1 = int(gy1 - y1), int(gy1 - y0)
                Rc, Gc, Bc = (R[r0:r1, c0:c1], G[r0:r1, c0:c1],
                              B[r0:r1, c0:c1])
                known = float(((Rc | Gc | Bc) > 0).mean())
                if best is None or known > best[0]:
                    best = (known, Rc, Gc, Bc,
                            f"{src}（随包身份格 {name}）")
        if best is None:
            return None
        return best[1], best[2], best[3], best[4]


    def _use_shipped(self, x0, y0, x1, y1):
        got = self._shipped_grid(x0, y0, x1, y1)
        if got is None:
            self.log("  正射身份层：无本地 tif 且随包身份格"
                     "不覆盖本帧，继续 Esri/下载回退")
            return False
        self.R, self.G, self.B, self.src = got
        self.x0, self.y1 = float(x0), float(y1)
        self.log(f"  正射身份层：命中随包身份格（{self.src}，"
                 f"{self.R.shape[1]}×{self.R.shape[0]} m，"
                 "无 tif 离线口径）")
        return True

    def _build(self, proj, half_w, half_h, esri):
        from pyproj import Transformer
        lats, lons = [], []
        for x in (-half_w - 60, half_w + 60):
            for y in (-half_h - 60, half_h + 60):
                la, lo = proj.inverse(x, y)
                lats.append(la)
                lons.append(lo)
        self._tf_fwd = Transformer.from_crs(
            "EPSG:4326", _TILE_CRS, always_xy=True)
        self._tf_inv = Transformer.from_crs(
            _TILE_CRS, "EPSG:4326", always_xy=True)
        xs, ys = self._tf_fwd.transform(
            [min(lons), max(lons)], [min(lats), max(lats)])
        x0, x1 = np.floor(min(xs)), np.ceil(max(xs))
        y0, y1 = np.floor(min(ys)), np.ceil(max(ys))
        key = hashlib.md5(
            f"{x0:.0f},{y0:.0f},{x1:.0f},{y1:.0f}".encode()
        ).hexdigest()[:12]
        self.src = None
        os.makedirs(_CACHE_DIR, exist_ok=True)
        cache = os.path.join(_CACHE_DIR, f"oi-{key}.npz")
        _tl=[]
        try:
            _tl=self._cov_tiles(None)[0]
            sig=hashlib.md5("|".join(sorted(f"{os.path.basename(t)}:{os.path.getsize(t)}" for t in _tl)).encode()).hexdigest()[:16]
        except Exception as e:
            sig="nosig"; self.log(f"  正射身份层：缓存签名不可算（{e}）")
        if esri is not None and getattr(esri,"img",None) is not None: sig+="|esri"
        if self._cache_valid(cache, sig):
            # grid-cache 命中：所用 npz 经统一瓦片服务登记
            # 一次（每进程一次；键口径逐字不动）。
            if not getattr(OrthoIdentity, "_grid_registered", False):
                OrthoIdentity._grid_registered = True
                try:
                    import tile_service
                    tile_service.register_file(
                        "cov2022-grid", os.path.basename(cache),
                        cache, source="cov-ortho-2022/grid-cache",
                        origin="local-archive", log=self.log)
                except Exception as e:
                    self.log("  正射身份层：格缓存登记跳过"
                             f"（tile_service 不可用：{e}）")
            z = np.load(cache)
            self.R, self.G, self.B = z["R"], z["G"], z["B"]
            self.x0, self.y1 = float(z["x0"]), float(z["y1"])
            self.src = str(z["src"])
            self.log(f"  正射身份层：命中格缓存（{self.src}，"
                     f"{self.R.shape[1]}×{self.R.shape[0]} m）")
        elif not _tl and self._use_shipped(x0, y0, x1, y1):
            pass
        else:
            gx = np.arange(x0, x1 + 1)
            gy = np.arange(y1, y0 - 1, -1)  # 行 0 = 北
            XX, YY = np.meshgrid(gx, gy)
            pts = np.stack([XX.ravel(), YY.ravel()], 1)
            rgb = self._sample_cov(
                pts, bbox_lonlat=(min(lons), min(lats),
                                  max(lons), max(lats)))
            if rgb is None:
                rgb = self._sample_cov_rest(pts)
                if rgb is not None:
                    self.src = "CoV 2022 正射 REST 瓦片"
            if rgb is None:
                rgb = self._sample_esri(pts, esri)
                self.src = "Esri z19 旁证"
            elif not getattr(self, "src", None):
                self.src = "CoV 2022 正射"
            if rgb is None:
                raise RuntimeError("CoV 瓦片与 Esri 影像均不可用")
            shp = XX.shape
            self.R = rgb[:, 0].reshape(shp)
            self.G = rgb[:, 1].reshape(shp)
            self.B = rgb[:, 2].reshape(shp)
            self.x0, self.y1 = float(x0), float(y1)
            _tmp=cache[:-4]+".tmp.npz"
            np.savez_compressed(_tmp, R=self.R, G=self.G, B=self.B,
                x0=self.x0, y1=self.y1, src=self.src, sig=sig)
            os.replace(_tmp, cache)
            try:
                _gi=os.path.join(_CACHE_DIR,".gitignore")
                if not os.path.exists(_gi): open(_gi,"w").write("*\n!.gitignore\n")
            except Exception: pass
            self.log(f"  正射身份层：格构建完成（{self.src}，"
                     f"{shp[1]}×{shp[0]} m）")
        self.known_frac=float(((self.R|self.G|self.B)>0).mean())
        self.cls, self.std5 = _classify_rgb(self.R, self.G, self.B)
        # 全格引擎坐标（向量化 Projector 公式），供掩膜采样
        H, W = self.cls.shape
        gx = self.x0 + np.arange(W) + 0.5
        gy = self.y1 - np.arange(H) - 0.5
        XX, YY = np.meshgrid(gx, gy)
        lon, lat = self._tf_inv.transform(XX, YY)
        ex = (lon - proj.lon0) * proj.kx
        ey = (lat - proj.lat0) * proj.ky
        if proj.decl:
            self.EX = ex * proj._cos - ey * proj._sin
            self.EY = ex * proj._sin + ey * proj._cos
        else:
            self.EX, self.EY = ex, ey
        self.ok = True
        OrthoIdentity.LAST = self
        OrthoIdentity.LAST_STATUS = {
            "ok": True, "source": getattr(self, "src", None),
            "known_frac": self.known_frac, "failure": None}


    # City of Vancouver 官方 2022 正射 ArcGIS REST 瓦片
    _COV_REST = ("https://tiles.arcgis.com/tiles/qrcTTRTwUoS8N47o"
                 "/arcgis/rest/services/Orthophotos_2022/MapServer"
                 "/tile/{z}/{y}/{x}")
    _COV_REST_Z = 19  # 0.2986 m/px，1 m 身份格足够；LOD21=7.5cm

    def _sample_cov_rest(self, pts):
        """CoV 官方 REST 瓦片取样（新区域主源，无 tif/无随包
        格时）。瓦片缓存 .tile-cache/cov2022-rest/，失败返回
        None 并公告，继续下一回退。"""
        import math, urllib.request
        from concurrent.futures import ThreadPoolExecutor
        z = self._COV_REST_Z
        lon, lat = self._tf_inv.transform(pts[:, 0], pts[:, 1])
        n = 2 ** z
        fx = (lon + 180.0) / 360.0 * n
        fy = (1.0 - np.log(np.tan(np.radians(lat)) +
              1.0 / np.cos(np.radians(lat))) / np.pi) / 2.0 * n
        tx, ty = fx.astype(int), fy.astype(int)
        px = ((fx - tx) * 256).astype(int)
        py = ((fy - ty) * 256).astype(int)
        cache = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             ".tile-cache", "cov2022-rest", str(z))
        os.makedirs(cache, exist_ok=True)
        tiles = sorted(set(zip(tx.tolist(), ty.tolist())))
        def fetch(t):
            x, y = t
            path = os.path.join(cache, f"{x}-{y}.jpg")
            if not os.path.exists(path):
                url = self._COV_REST.format(z=z, y=y, x=x)
                req = urllib.request.Request(
                    url, headers={"User-Agent": "OrienteeringMap/6.70"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                if data[:2] != b"\xff\xd8":
                    raise RuntimeError(f"tile {x},{y} not JPEG")
                open(path + ".tmp", "wb").write(data)
                os.replace(path + ".tmp", path)
            from PIL import Image
            return t, np.asarray(Image.open(path).convert("RGB"))
        imgs, failed = {}, 0
        with ThreadPoolExecutor(max_workers=8) as ex:
            for fut in [ex.submit(fetch, t) for t in tiles]:
                try:
                    t, img = fut.result(); imgs[t] = img
                except Exception:
                    failed += 1
        if not imgs:
            self.log(f"  正射身份层：⚠ CoV REST 瓦片全失败"
                     f"（{failed}/{len(tiles)}），继续回退")
            return None
        rgb = np.zeros((len(pts), 3), np.uint8)
        for t, img in imgs.items():
            m = (tx == t[0]) & (ty == t[1])
            rgb[m] = img[py[m], px[m]]
        self.log(f"  正射身份层：CoV 官方 REST 2022 正射 z{z} "
                 f"瓦片 {len(imgs)}/{len(tiles)}（失败 {failed}；"
                 "© City of Vancouver, OGL-Vancouver）")
        return rgb

    def _cov_tiles(self, bbox_lonlat=None):
        """经统一瓦片服务（tile_service）取 CoV 2022 瓦片
        列表：本地归档优先（cov_local_tiles，逐个哈希登
        记）；为空且给了帧 bbox 时，同样尝试门户取名
        （cov_facet_names）＋下载（cov_try_download）一次，
        下载产出的 tif 若落在瓦片缓存目录
        CACHE_ROOT/cov2022/geotiff/ 则纳入，下载后归档目
        录新增的瓦片同样纳入。返回 (tiles, attempt)；
        attempt 为下载尝试记录（未尝试时 None）。本方法
        不自带任何下载逻辑，只调 tile_service。"""
        try:
            import tile_service
        except Exception as e:
            self.log("  正射身份层：统一瓦片服务 tile_service "
                     f"不可用（{e}），CoV 瓦片列表为空")
            return [], {"names": [], "results": {},
                        "error": f"tile_service import failed: {e}"}
        tiles = [str(p) for p in
                 tile_service.cov_local_tiles(self.log)]
        if tiles or bbox_lonlat is None:
            return tiles, None
        lon0, lat0, lon1, lat1 = bbox_lonlat
        names = list(tile_service.cov_facet_names(
            lon0, lat0, lon1, lat1, self.log))
        attempt = {"names": names, "results": {}}
        if not names:
            self.log("  正射身份层：本地无 CoV 2022 归档瓦片，"
                     "门户 API 对该帧无覆盖瓦片名，未尝试下载")
            return [], attempt
        attempt["results"] = dict(
            tile_service.cov_try_download(names, self.log))
        self.log("  正射身份层：本地无归档瓦片，已尝试后台下载 "
                 f"{len(names)} 块：{attempt['results']}")
        root = getattr(tile_service, "CACHE_ROOT", None)
        if root is None:
            root = os.environ.get("ORIMAP_TILE_CACHE") or None
        if root is not None:
            import glob as _glob
            dl = sorted(_glob.glob(os.path.join(
                str(root), "cov2022", "geotiff", "*.tif")))
            if dl:
                return dl, attempt
        tiles = [str(p) for p in
                 tile_service.cov_local_tiles(self.log)]
        return tiles, attempt

    def _sample_cov(self, pts, bbox_lonlat=None):
        import rasterio
        tiles, attempt = self._cov_tiles(bbox_lonlat)
        if not tiles:
            if attempt is not None:
                self.log("  正射身份层：CoV 2022 瓦片不可用"
                         f"（下载尝试：names={attempt.get('names')}，"
                         f"results={attempt.get('results')}），"
                         "回退 Esri 旁证")
            return None
        out = np.zeros((len(pts), 3), np.uint8)
        hit = np.zeros(len(pts), bool)
        for tp in tiles:
          try:
            with rasterio.open(tp) as ds:
                b = ds.bounds
                m = (~hit) & (pts[:, 0] >= b.left) & \
                    (pts[:, 0] < b.right) & (pts[:, 1] >= b.bottom) & \
                    (pts[:, 1] < b.top)
                if not m.any():
                    continue
                vals = np.array(list(ds.sample(pts[m])))
                if vals.shape[1] >= 4:
                    good = vals[:, 3] > 0
                else:
                    good = np.ones(len(vals), bool)
                idx = np.where(m)[0][good]
                out[idx] = vals[good][:, :3]
                hit[idx] = True
          except Exception as e:
            self.tile_errors.append(f"{os.path.basename(str(tp))}: {e!r}"[:200])
            self.log(f"  正射身份层：瓦片读取失败已跳过 {os.path.basename(str(tp))}（{e}）")
            continue
        if hit.mean() < 0.5:
            return None
        return out

    def _sample_esri(self, pts, esri):
        if esri is None or getattr(esri, "img", None) is None:
            return None
        import math
        lon, lat = self._tf_inv.transform(pts[:, 0], pts[:, 1])
        meta = esri.meta
        n = 2.0 ** meta["z"]
        px = (lon + 180.0) / 360.0 * n * 256 - meta["xa"] * 256
        latr = np.radians(lat)
        py = ((1.0 - np.log(np.tan(latr) + 1 / np.cos(latr))
               / math.pi) / 2.0 * n * 256 - meta["ya"] * 256)
        img = np.asarray(esri.img).astype(float)
        out = np.zeros((len(pts), 3), np.uint8)
        for ch in range(3):
            out[:, ch] = ndimage.map_coordinates(
                img[:, :, ch], [py, px], order=1,
                mode="constant", cval=0)
        if (out.sum(axis=1) == 0).mean() > 0.5:
            return None
        return out

    # ---------- 坐标互转 ----------
    def _xy_to_grid_rc(self, polys_xy):
        """引擎 XY 多边形列表 → 格内掩膜（并集）。用预计算
        的全格引擎坐标 EX/EY 做点内测试（向量化）。"""
        from matplotlib.path import Path as MplPath
        H, W = self.cls.shape
        mask = np.zeros((H, W), bool)
        _flat = []
        for _p in polys_xy:
            if _p is None or _p.is_empty:
                continue
            if _p.geom_type == "MultiPolygon":
                _flat.extend(list(_p.geoms))
            else:
                _flat.append(_p)
        for poly in _flat:
            minx, miny, maxx, maxy = poly.bounds
            sub = (self.EX >= minx - 2) & (self.EX <= maxx + 2) & \
                (self.EY >= miny - 2) & (self.EY <= maxy + 2)
            rows = np.where(sub.any(axis=1))[0]
            cols_ = np.where(sub.any(axis=0))[0]
            if not len(rows) or not len(cols_):
                continue
            r0, r1 = rows.min(), rows.max() + 1
            c0, c1 = cols_.min(), cols_.max() + 1
            pts = np.stack([self.EX[r0:r1, c0:c1].ravel(),
                            self.EY[r0:r1, c0:c1].ravel()], 1)
            verts = np.asarray(poly.exterior.coords)
            inside = MplPath(verts).contains_points(pts).reshape(
                r1 - r0, c1 - c0)
            for hole in poly.interiors:
                hv = np.asarray(hole.coords)
                inh = MplPath(hv).contains_points(pts).reshape(
                    r1 - r0, c1 - c0)
                inside &= ~inh
            mask[r0:r1, c0:c1] |= inside
        return mask

    def _contour_poly(self, comp_mask):
        """格分量 → 引擎 XY 多边形（保洞，2026-12-20）。

        旧口径只取最大外环、洞全填：green_ground 轮廓吞
        掉洞内草坪、park 轮廓吞掉洞内植被，身份面彼此
        重叠，终局互斥划分按植被优先把草坪盖成绿——
        身份证据在成面一步丢失。改偶奇深度：环按面积
        降序，深度偶数加、奇数挖洞。返回 Polygon 或
        MultiPolygon（调用方按 geoms 拆分）。"""
        from shapely.geometry import Polygon as ShPoly
        from shapely.ops import unary_union as _uu_cp
        from skimage import measure as skim
        conts = skim.find_contours(comp_mask.astype(float), 0.5)
        if not conts:
            return None
        rings = []
        for rc in conts:
            if len(rc) < 4:
                continue
            gx = self.x0 + rc[:, 1]
            gy = self.y1 - rc[:, 0]
            lon, lat = self._tf_inv.transform(gx, gy)
            xy = [self.proj(la, lo) for la, lo in zip(lat, lon)]
            if len(xy) < 4:
                continue
            p = ShPoly(xy)
            if not p.is_valid:
                p = p.buffer(0)
            for q in (list(p.geoms) if p.geom_type
                      == "MultiPolygon" else [p]):
                if q.geom_type == "Polygon" and not q.is_empty \
                        and q.area >= 1.0:
                    rings.append(q)
        if not rings:
            return None
        rings.sort(key=lambda q: q.area, reverse=True)
        result = None
        for i, ring in enumerate(rings):
            depth = sum(1 for other in rings[:i]
                        if other.contains(ring.representative_point()))
            if depth % 2 == 0:
                result = ring if result is None \
                    else _uu_cp([result, ring])
            elif result is not None:
                result = result.difference(ring)
        if result is None or result.is_empty:
            return None
        if not result.is_valid:
            result = result.buffer(0)
        return result if not result.is_empty else None

    # ---------- 身份成面 ----------
    def faces(self, zones_xy, planes_xy, parking_xy, exist_xy,
              overlay=False, veg_zones_xy=None, bed_zones_xy=None,
              forest_lawn_zones_xy=None, ground_grid=None):
        """返回 [(kind, poly, area)]，kind ∈ park /
        planting_bed / green_ground。zones 外不落面；
        parking 面内不落面（定案）；与 exist（已有具体
        地物面）重叠 ≥50% 的跳过。overlay=True（第五轮
        纠错覆盖口径）：不做 exist 跳过——身份面要在争
        议地面纠正既有面，冲突由调用方的差分优先级处
        理；草坪掩膜并入 Esri 夏季证据（见
        _esri_lawn_mask）。veg_zones_xy 给定时，
        green_ground 只在该作用域内成面：植被地面是建
        成区概念（硬面簇内的植被坡/林缘地面）——公园
        开敞作用域只对草坪/栽植带成立，全园 VEGD 是林
        冠本身、不是地面身份（第五轮首跑实证：全园
        green_ground 52.6 万 m² 泛滥）。"""
        zone = self._xy_to_grid_rc(zones_xy)
        if not zone.any():
            return [], {}
        zone_v = self._xy_to_grid_rc(veg_zones_xy) \
            if veg_zones_xy is not None else zone
        # 栽植带作用域（第五轮补）：床体语义是「铺装面
        # 上/旁的栽植」——作用域应跟随铺装面本身（调用方
        # 传全部铺装面外扩 10 m），不跟随 ≥5,000 m² 硬
        # 面簇（西侧裙边小簇够不着成区，橄榄 358 账实
        # 证）。bed 两目标（SOIL/VEGD 落铺装面）用 zone_b。
        zone_b = zone | self._xy_to_grid_rc(bed_zones_xy) \
            if bed_zones_xy is not None else zone
        plane = self._xy_to_grid_rc(planes_xy) & zone
        park_m = self._xy_to_grid_rc(parking_xy) & zone
        cls = self.cls.copy()
        # 3×3 众数滤波去椒盐（逐类计数 argmax，只在区内）
        cnts = []
        for k in range(6):
            cnts.append(ndimage.uniform_filter(
                (cls == k).astype(np.float32), 3))
        cls_f = np.argmax(np.stack(cnts), axis=0).astype(np.uint8)
        _fz_all = self._xy_to_grid_rc(forest_lawn_zones_xy) \
            if forest_lawn_zones_xy else None
        cls = np.where(zone | _fz_all, cls_f, cls) \
            if _fz_all is not None else np.where(zone, cls_f, cls)
        stats = {"zone_cells": int(zone.sum()),
                 "paved_frac_in_zone":
                     float((cls[zone] == PAVED).mean())}
        # 身份目标掩膜
        targets = []
        lawn_m = zone & (cls == LAWN)
        _el = self._esri_lawn_mask()
        if _el is not None:
            lawn_m = lawn_m | (zone & _el & (cls != VEGD))
            stats["esri_lawn_cells"] = int((zone & _el).sum())
        targets.append(("park", lawn_m, 25.0))
        # 林地身份面内草坪切分（2026-12-20）：forest_unknown
        # 身份面常圈进草坪（QE 文献门评测：405 的 60.5%、
        # 假绿 46.7% 压成图草坪黄，同一病——身份作用域
        # 此前只有硬面簇＋公园开敞面，林内草坪从未被辨
        # 识，处理中丢失）。林内只认 CoV 落叶季 LAWN 格
        # （亮绿低纹理、冠层落叶后地面可见），不并 Esri
        # 夏季补证——夏照冠层间隙读绿不作林内草坪证据。
        # 草坪面经纠错覆盖裁软面（forest_unknown 在
        # _soft_id 内），把草坪从林地身份面切出归 401。
        if _fz_all is not None:
            _fl = _fz_all & (cls == LAWN) & ~lawn_m
            stats["forest_lawn_cells"] = int(_fl.sum())
            targets.append(("park", _fl, 25.0))
        soil_in = zone_b & (cls == SOIL) & plane
        targets.append(("planting_bed", soil_in, 20.0))
        vegd_in = zone_b & (cls == VEGD) & plane
        targets.append(("planting_bed", vegd_in, 25.0))
        vegd_out = zone_v & (cls == VEGD) & ~plane & ~park_m
        # green_ground 身份地面证据收紧（2026-12-20）：冬照
        # VEGD 是冠层读数，冠下草坪同读深绿；身份带 406
        # 下限，须地面层佐证（低带份额达既有 406 阶梯界）
        # 才认。地面采样充足而份额不足 = 冠层读数，不落
        # 身份、交回下层；地面采样不足 = 证据缺席，保留
        # 并记账。无低带格公告降级保留旧口径，不静默。
        # SOIL 裸土是地面读数，不走本门（见 soil_out）。
        stats["green_ground_vegd_cells_before"] = int(vegd_out.sum())
        if ground_grid is not None:
            try:
                import lidar_lowband as _lb_gg
                _ev = _lb_gg.ground_identity_evidence(
                    ground_grid, self.EX, self.EY)
            except Exception as _gge:
                _ev = None
                self.log(f"  正射身份层：⚠ green_ground 地面"
                         f"证据门失效（{_gge}），保留旧口径")
            if _ev is not None:
                _dropped = vegd_out & ~_ev["keep"]
                stats["green_ground_vegd_cells_dropped_canopy"] = \
                    int(_dropped.sum())
                stats["green_ground_vegd_cells_unknown_kept"] = \
                    int((vegd_out & ~_ev["sampled"]).sum())
                stats["green_ground_ground_gate"] = {
                    "win_m": _ev["win_m"], "thr": _ev["thr"],
                    "gnd_gate": _ev["gnd_gate"]}
                vegd_out = vegd_out & _ev["keep"]
        else:
            # 合并轮冲突解决：两支线各有一套 green_ground 门
            # （lawn 支线 9 m 格份额+夏照佐证 / green-ground
            # 支线 15 m 窗+证据缺席保留），同阈值同证据不双门
            # 叠加。低带在场走 15 m 门（上）；无低带时嫁接
            # lawn 支线夏照佐证：夏季同处读 VEGD/SOIL 才认，
            # 读草坪/铺装不认；夏照也无才保留旧口径记账。
            stats["green_ground_ground_gate"] = None
            _cls_e = self._esri_cls() \
                if vegd_out.any() else None
            if _cls_e is not None:
                _summer_ok = (_cls_e == VEGD) \
                    | (_cls_e == SOIL)
                stats["green_ground_cut_summer_cells"] = \
                    int((vegd_out & ~_summer_ok).sum())
                stats["green_ground_kept_no_source_cells"] = 0
                vegd_out = vegd_out & _summer_ok
                self.log("  正射身份层：无低带格，green_ground "
                         "走夏照佐证口径（切 "
                         f"{stats['green_ground_cut_summer_cells']}"
                         " 格）")
            else:
                stats["green_ground_cut_summer_cells"] = 0
                stats["green_ground_kept_no_source_cells"] = \
                    int(vegd_out.sum())
                self.log("  正射身份层：⚠ 无低带格且无夏照，"
                         "green_ground 保留旧口径（冠层读数"
                         "未收紧，记账）")
        stats["green_ground_vegd_cells_after"] = int(vegd_out.sum())
        targets.append(("green_ground", vegd_out, 25.0))
        soil_out = zone_v & (cls == SOIL) & ~plane & ~park_m
        targets.append(("green_ground", soil_out, 40.0))
        exist_m = self._xy_to_grid_rc(exist_xy)
        out = []
        for kind, m, min_a in targets:
            m = m & ~park_m  # 停车场内一律不落面（定案）
            lb, n = ndimage.label(m, structure=np.ones((3, 3)))
            for i in range(1, n + 1):
                sel = lb == i
                cnt = int(sel.sum())
                if cnt < min_a:
                    continue
                if not overlay and exist_m[sel].mean() >= 0.5:
                    continue
                poly = self._contour_poly(sel)
                if poly is None or poly.area < 0.5 * cnt:
                    continue
                try:
                    poly = poly.simplify(0.8)
                    if poly.is_empty or not poly.is_valid:
                        continue
                except Exception:
                    continue
                out.append((kind, poly, float(cnt)))
        stats["faces"] = {k: sum(1 for kk, _, _ in out if kk == k)
                          for k in ("park", "planting_bed",
                                    "green_ground")}
        stats["areas"] = {k: round(sum(a for kk, _, a in out
                                        if kk == k), 0)
                          for k in stats["faces"]}
        return out, stats


# ---------------- 停车场细节 ----------------

def parking_detail(esri, parking_polys, proj, log=print,
                   dividers=()):
    """从 Esri z19 提取停车场分隔带轮廓＋排线短划。

    返回 {"rows": [((x1,y1),(x2,y2))...]（分隔带行中线）,
          "ticks": [((x1,y1),(x2,y2))...]（排线短划）,
          "polys": parking_polys}（引擎 XY）。提取不够格
    （行内短划 <6 或晶格覆盖 <50%）整行不画——宁缺勿造。

    dividers（引擎 XY 的 OSM relation 内环面，测绘几
    何）：给定且落在场内者优先作带锚——混凝土带面上
    冠团 blob 只剩碎冠、轴向不可靠（QE 山顶场实证：
    blob 法 4 行且多误锚，环带几何与正射岛排逐条吻
    合）。环带不发 row（岛体由引擎岛层单独成面），只
    作排线锚；与环重叠 ≥50% 的 blob 带让位环带。
    """
    from shapely.geometry import Polygon as ShPoly
    res = {"rows": [], "ticks": [], "polys": list(parking_polys)}
    if esri is None or getattr(esri, "img", None) is None:
        return res
    # 未缓冲场面并集：row 落位守卫用（提取窗按 +3 m 缓
    # 冲扩过界，场外线不得冒充分隔带行）。
    _orig_u = None
    try:
        from shapely.ops import unary_union as _uu0
        _pp0 = [p for p in parking_polys
                if p is not None and not p.is_empty]
        if _pp0:
            _orig_u = _uu0(_pp0)
    except Exception:
        _orig_u = None
    _parts = []
    for _p in parking_polys:
        if _p is None or _p.is_empty:
            continue
        if _p.geom_type == "MultiPolygon":
            _parts.extend(list(_p.geoms))
        elif _p.geom_type == "Polygon":
            _parts.append(_p)
    # 提取口径（实测修正）：OSM 场界常比实地场面窄
    # （QE 山顶场 relation 8,566 m² vs 成图场面
    # ≈11,000 m²），贴边分隔带被场界切碎、长度/面积
    # 门不过 → 整场只剩 1 行。提取前各场 +3 m 缓冲后
    # 合并相邻场（碎片带回到整带再过门）；抑制树环
    # 用的 polys 仍为原界（res["polys"] 不动）。
    try:
        from shapely.ops import unary_union as _uu_pk
        _buf = _uu_pk([_p.buffer(3.0) for _p in _parts])
        if _buf.geom_type == "MultiPolygon":
            _parts = list(_buf.geoms)
        elif _buf.geom_type == "Polygon":
            _parts = [_buf]
    except Exception:
        pass
    parking_polys = _parts
    from ortho_imagery import _latlon_of, _px_of
    img = np.asarray(esri.img).astype(np.int16)
    R, G, B = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    bright = (R + G + B) / 3.0
    # 白顶帽：原图 − 开运算，提取小于结构元的亮线
    # （排线白漆）；黑顶帽（闭运算差）提的是暗缝，
    # 方向相反，第一版误用导致剖面无峰。
    tophat = bright - ndimage.grey_opening(bright, size=(9, 9))
    for poly in parking_polys:
        if poly is None or poly.is_empty or poly.area < 800:
            continue
        cs = [proj.inverse(x, y) for x, y in
              [poly.bounds[:2], (poly.bounds[0], poly.bounds[3]),
               poly.bounds[2:], (poly.bounds[2], poly.bounds[1])]]
        pxs, pys = [], []
        for la, lo in cs:
            a, b = _px_of(la, lo, esri.meta)
            pxs.append(a)
            pys.append(b)
        x0, x1 = int(min(pxs)) - 4, int(max(pxs)) + 4
        y0, y1 = int(min(pys)) - 4, int(max(pys)) + 4
        x0 = max(x0, 0)
        y0 = max(y0, 0)
        x1 = min(x1, bright.shape[1])
        y1 = min(y1, bright.shape[0])
        if x1 - x0 < 40 or y1 - y0 < 40:
            continue
        sub_b = bright[y0:y1, x0:x1]
        sub_t = tophat[y0:y1, x0:x1]
        shp = sub_b.shape
        # 场面掩膜（px 空间）：多边形顶点经 latlon→px
        from matplotlib.path import Path as MplPath
        vx, vy = [], []
        for xx, yy in poly.exterior.coords:
            la, lo = proj.inverse(xx, yy)
            a, b = _px_of(la, lo, esri.meta)
            vx.append(a - x0)
            vy.append(b - y0)
        rr, cc = np.mgrid[0:shp[0], 0:shp[1]]
        lotm = MplPath(np.stack([vx, vy], 1)).contains_points(
            np.stack([cc.ravel(), rr.ravel()], 1)).reshape(shp)
        lotm_in = ndimage.binary_erosion(lotm, np.ones((7, 7)))
        # 分隔带条：场内植被/裸土岛（草条读 LAWN、灌木
        # 读 VEGD、裸土读 SOIL，三类全取），闭合树影
        # 断口后成条，面积 ≥12 m²
        m_per_px = 0.195
        sub_rgb = img[y0:y1, x0:x1]
        cls_s, _ = _classify_rgb(sub_rgb[:, :, 0], sub_rgb[:, :, 1],
                                  sub_rgb[:, :, 2])
        isl = lotm_in & ((cls_s == VEGD) | (cls_s == SOIL)
                         | (cls_s == LAWN))
        isl = ndimage.binary_closing(isl, np.ones((9, 9)))
        isl = ndimage.binary_opening(isl, np.ones((3, 3)))
        isl &= lotm_in
        lb, n = ndimage.label(isl, structure=np.ones((3, 3)))
        strips_px = []
        for i in range(1, n + 1):
            sel = lb == i
            cnt = int(sel.sum())
            if cnt * m_per_px ** 2 < 12:
                continue
            ys, xs = np.where(sel)
            w = xs.max() - xs.min() + 1
            h = ys.max() - ys.min() + 1
            if max(w, h) * m_per_px < 10 and cnt * m_per_px ** 2 < 40:
                continue  # 既不成长条也不成块的碎片（如单车）弃
            strips_px.append(sel)
        # 分隔带内环（OSM 测绘几何）栅格化作带锚（见
        # 函数头注）：环须 ≥85% 落在本场（缓冲后）内。
        ring_masks = []
        for _dv in (dividers or ()):
            try:
                if _dv is None or _dv.is_empty:
                    continue
                if not poly.contains(_dv.centroid):
                    continue
                if _dv.intersection(poly).area \
                        < 0.85 * _dv.area:
                    continue
                _rvx, _rvy = [], []
                for _xx, _yy in _dv.exterior.coords:
                    _la, _lo = proj.inverse(_xx, _yy)
                    _a, _b = _px_of(_la, _lo, esri.meta)
                    _rvx.append(_a - x0)
                    _rvy.append(_b - y0)
                _rm = MplPath(np.stack([_rvx, _rvy], 1)) \
                    .contains_points(
                        np.stack([cc.ravel(), rr.ravel()], 1)) \
                    .reshape(shp)
                _rm &= lotm
                if int(_rm.sum()) * m_per_px ** 2 >= 12:
                    ring_masks.append(_rm)
            except Exception:
                continue
        _ring_u = np.zeros(shp, bool)
        for _rm in ring_masks:
            _ring_u |= _rm
        if ring_masks:
            strips_px = [_s for _s in strips_px
                         if int((_s & _ring_u).sum())
                         < 0.5 * max(1, int(_s.sum()))]
        isl_eff = isl | _ring_u
        strips_all = [(s, False) for s in strips_px] + \
            [(m, True) for m in ring_masks]
        # 分隔带行：冠团长轴＝行轴（树冠团宽 5–27 m，
        # 不是带宽——带本体是冠下草条，宽约 1.7 m，
        # 成图实测口径）；行画法＝中线 ±0.85 m 双边线。
        # 排线：逐轴向格以团边缘为车道起点做白顶帽剖
        # 面，主导间距晶格只选真峰、不造划。
        lane_all = lotm_in & ~isl_eff
        _lyA, _lxA = np.where(lane_all)
        _r11_strips = []
        for sel, _is_ring in strips_all:
            ys, xs = np.where(sel)
            if len(xs) < 30:
                continue
            P = np.stack([xs, ys], 1).astype(float)
            cen = P.mean(0)
            _, _, _vt = np.linalg.svd(P - cen,
                                      full_matrices=False)
            ax = _vt[0]  # 主轴（Vt 首行；误取 U 行是旧 bug）
            nrm = np.array([-ax[1], ax[0]])
            rel = P - cen
            t = rel @ ax
            sn = rel @ nrm
            t0, t1 = float(t.min()), float(t.max())
            if (t1 - t0) * m_per_px < 20:
                continue
            if sel.sum() * m_per_px ** 2 < 40:
                continue
            if os.environ.get("ORIMAP_R11_STRIPDUMP"):
                _r11_strips.append({
                    "ring": bool(_is_ring),
                    "area": round(float(sel.sum()) * m_per_px ** 2, 1),
                    "axis_len": round((t1 - t0) * m_per_px, 1),
                    "nr0": len(res["rows"]), "nt0": len(res["ticks"]),
                    "cen": [round(float(v), 1) for v in cen]})
            # 行中线（两端各收 3%）→ 引擎 XY
            ta = t0 + 0.03 * (t1 - t0)
            tb = t1 - 0.03 * (t1 - t0)
            _e1 = cen + ax * ta
            _e2 = cen + ax * tb
            la1, lo1 = _latlon_of(_e1[0] + x0, _e1[1] + y0,
                                  esri.meta)
            la2, lo2 = _latlon_of(_e2[0] + x0, _e2[1] + y0,
                                  esri.meta)
            # 行候选（第十一轮改：先记候选，排线提取后
            # 再过终判两门——见 strip 末尾终判块）。
            _row_cand = None
            _nt0_row = len(res["ticks"])
            _width_med = None
            if not _is_ring:
                # row 落位守卫（QE 山顶场实证）：环锚场
                # 的 blob 行多为误读（场外缘径/车列/场界
                # 阴影冒充带行，合图里读作平面线碎）——
                # 有环锚的场 blob 不发行（岛体另层成面、
                # 排线照常）；无环锚的场，行须 ≥80% 长
                # 度落在未缓冲场面内才发。
                _keep_row = True
                if ring_masks:
                    _keep_row = False
                elif _orig_u is not None:
                    try:
                        from shapely.geometry import \
                            LineString as _LSr
                        _rp1 = proj(la1, lo1)
                        _rp2 = proj(la2, lo2)
                        _rl = _LSr([_rp1, _rp2])
                        if _rl.length > 0 and \
                                _rl.intersection(
                                    _orig_u).length \
                                < 0.8 * _rl.length:
                            _keep_row = False
                    except Exception:
                        pass
                if _keep_row:
                    _row_cand = (proj(la1, lo1),
                                 proj(la2, lo2))
            # 逐轴向格（2 px）团边缘
            tbins = np.arange(t0, t1, 2.0)
            if len(tbins) < 12:
                continue
            bi_s = np.clip(np.digitize(t, tbins) - 1,
                           0, len(tbins) - 1)
            edge_p = np.full(len(tbins), -np.inf)
            edge_m = np.full(len(tbins), np.inf)
            np.maximum.at(edge_p, bi_s, sn)
            np.minimum.at(edge_m, bi_s, sn)
            edge_p[~np.isfinite(edge_p)] = np.nan
            edge_m[~np.isfinite(edge_m)] = np.nan
            for edge in (edge_p, edge_m):
                ok = ~np.isnan(edge)
                if ok.sum() >= 2:
                    edge[~ok] = np.interp(
                        np.where(~ok)[0], np.where(ok)[0],
                        edge[ok])
            _wdt = (edge_p - edge_m) * m_per_px
            _wdt = _wdt[np.isfinite(_wdt)]
            if len(_wdt):
                _width_med = float(np.median(_wdt))
            if os.environ.get("ORIMAP_R11_STRIPDUMP") and _r11_strips:
                if len(_wdt):
                    _r11_strips[-1]["width_med"] = round(
                        float(np.median(_wdt)), 2)
                    _r11_strips[-1]["width_p90"] = round(
                        float(np.percentile(_wdt, 90)), 2)
            # 车道点按条带 bbox 裁剪
            near = (np.abs(_lxA - xs.mean()) <
                    (xs.max() - xs.min()) / 2 + 60) & \
                (np.abs(_lyA - ys.mean()) <
                 (ys.max() - ys.min()) / 2 + 60)
            ly = _lyA[near]
            lx = _lxA[near]
            if len(lx) < 60:
                continue
            LP = np.stack([lx, ly], 1).astype(float)
            lrel = LP - cen
            lt = lrel @ ax
            ln = lrel @ nrm
            bidx = np.clip(np.digitize(lt, tbins) - 1,
                           0, len(tbins) - 1)
            for side in (1, -1):
                edge = edge_p if side > 0 else edge_m
                e_at = edge[bidx]
                d = side * (ln - e_at)
                band = (d >= -1) & (d <= 34) & ~np.isnan(e_at)
                if band.sum() < 60:
                    continue
                # 逐格中位数剖面（不用均值：停放车辆的
                # 强顶帽响应会淹没排线弱峰，中位数抗之）
                _vals = sub_t[ly[band], lx[band]]
                _bb = bidx[band]
                prof = np.zeros(len(tbins))
                for _b in range(len(tbins)):
                    _v = _vals[_bb == _b]
                    if len(_v) >= 4:
                        prof[_b] = np.median(_v)
                prof = ndimage.uniform_filter1d(prof, 2)
                from scipy.signal import find_peaks
                p90 = np.percentile(prof[prof > 0], 90) \
                    if (prof > 0).any() else 0
                peaks, props = find_peaks(
                    prof, distance=5,
                    prominence=max(0.8, 0.12 * p90))
                if len(peaks) < 6:
                    continue
                pk_m = tbins[peaks] * m_per_px
                dif = np.diff(pk_m)
                core = dif[(dif >= 2.0) & (dif <= 3.6)]
                if len(core) < 4:
                    continue
                s_star = float(np.median(core))
                best_o, best_hits = None, -1
                for o in np.arange(0, s_star, 0.1):
                    lat_pos = o + np.arange(
                        -1, (pk_m.max() - o) / s_star + 2) * s_star
                    hits = sum(
                        1 for p in pk_m
                        if np.min(np.abs(lat_pos - p)) <= 0.45)
                    if hits > best_hits:
                        best_o, best_hits = o, hits
                if best_o is None:
                    continue
                lat_pos = best_o + np.arange(
                    -1, (pk_m.max() - best_o) / s_star + 2) * s_star
                kept = [i for i, p in enumerate(pk_m)
                        if np.min(np.abs(lat_pos - p)) <= 0.45]
                in_range = lat_pos[(lat_pos >= pk_m.min() - 0.1)
                                   & (lat_pos <= pk_m.max() + 0.1)]
                if len(kept) < 6 or len(in_range) == 0 \
                        or len(kept) / len(in_range) < 0.5:
                    continue
                for ki in kept:
                    pk = peaks[ki]
                    tp = float(tbins[pk])
                    ev = float(edge[pk])
                    if np.isnan(ev):
                        continue
                    base = cen + ax * tp + nrm * (ev - side * 2)
                    end = None
                    bad = 0
                    for dd in np.arange(1, 36):
                        q = cen + ax * tp + nrm * ev \
                            + nrm * side * dd
                        qi = (int(round(q[1])), int(round(q[0])))
                        if not (0 <= qi[0] < shp[0]
                                and 0 <= qi[1] < shp[1]):
                            end = dd - 1
                            break
                        if not lotm_in[qi] or isl_eff[qi]:
                            bad += 1
                            if bad >= 3:
                                end = dd - 3
                                break
                        else:
                            bad = 0
                    if end is None:
                        end = 35
                    if end * m_per_px < 2.2:
                        continue
                    q2 = base + nrm * side * end
                    la1, lo1 = _latlon_of(base[0] + x0,
                                          base[1] + y0, esri.meta)
                    la2, lo2 = _latlon_of(q2[0] + x0,
                                          q2[1] + y0, esri.meta)
                    res["ticks"].append(
                        (proj(la1, lo1), proj(la2, lo2)))
            # 行终判（第十一轮双线定名修复）：blob 行的
            # 绘制语义是 1.7 m 宽分隔带中线——strip 本
            # 体须真是「带」且真分隔车位行。两门（同缺
            # 一不可）：①宽度门——strip 逐格宽中位
            # ≤3.5 m（QE 实测：真分隔带 1.7–2.9 m；本
            # 轮两对平行双线的 strip 宽 18.2/35.4 m，
            # 是车列/场面团块冒充）；②排线门——strip
            # 须锚定 ≥6 划晶格合格排线（无车位行可分
            # 隔者不成分隔带；本轮 15 行排线锚定均为
            # 0）。面内线判据（Lijian 2026-11-28）：
            # 线须能指回已确认地物，两门即其操作化。
            if _row_cand is not None:
                _ticks_d = len(res["ticks"]) - _nt0_row
                if _width_med is not None \
                        and _width_med <= 3.5 \
                        and _ticks_d >= 6:
                    res["rows"].append(_row_cand)
        if os.environ.get("ORIMAP_R11_STRIPDUMP"):
            for _si, _se in enumerate(_r11_strips):
                _nxt = _r11_strips[_si + 1] if _si + 1 < len(
                    _r11_strips) else None
                _se["rows_d"] = (_nxt["nr0"] if _nxt else len(
                    res["rows"])) - _se.pop("nr0")
                _se["ticks_d"] = (_nxt["nt0"] if _nxt else len(
                    res["ticks"])) - _se.pop("nt0")
                log(f"  [R11STRIP] poly@({poly.centroid.x:.0f},"
                    f"{poly.centroid.y:.0f}) {_se}")
        log(f"  正射身份层：停车场 @{poly.centroid.x:.0f},"
            f"{poly.centroid.y:.0f} 分隔带行 "
            f"{len(res['rows'])} 行（累计）、排线累计 "
            f"{len(res['ticks'])} 划、环锚带 "
            f"{len(ring_masks)} 条")
    return res
