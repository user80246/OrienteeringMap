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
        self._paved = None
        self._veg = None
        if os.environ.get("ORIMAP_ORTHO", "1") == "0":
            return
        try:
            self._build(proj, half_w, half_h)
            self.ok = True
        except Exception as e:
            log(f"  影像：正射影像不可用（{e}），回退纯 DTM 口径")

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
        if png.exists() and js.exists():
            self.meta = json.loads(js.read_text())
            self.img = Image.open(png)
            self.img.load()
            self.log(f"  影像：命中缓存 {key}（{self.img.size[0]}×"
                     f"{self.img.size[1]}）")
            return
        W, H = (xb - xa + 1) * 256, (yb - ya + 1) * 256
        img = Image.new("RGB", (W, H))
        jobs = [(tx, ty) for ty in range(ya, yb + 1)
                for tx in range(xa, xb + 1)]
        done = 0
        with ThreadPoolExecutor(max_workers=16) as ex:
            for tx, ty, tile in ex.map(_fetch_tile, jobs):
                img.paste(tile, ((tx - xa) * 256, (ty - ya) * 256))
                done += 1
        self.meta = {"z": Z, "xa": xa, "ya": ya, "xb": xb, "yb": yb,
                     "width_px": W, "height_px": H}
        img.save(png)
        js.write_text(json.dumps(self.meta))
        self.img = img
        self.log(f"  影像：Esri z19 拼接完成 {W}×{H}（{done} 瓦片，"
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

    def paved_fraction(self, poly_xy):
        return self._fraction(poly_xy, "_paved")

    def canopy_fraction(self, poly_xy):
        """冠层（暗绿）覆盖占比——仅参考，不参与定级。"""
        return self._fraction(poly_xy, "_veg_dark")
