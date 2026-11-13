#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自动定向越野地图生成器 v6.33
==========================
输入一个地点（地名或经纬度），自动：
  1. 从 OpenStreetMap（Overpass API）拉取公开地理数据：道路、小径、建筑、水系、植被/土地覆盖；
  2. 拉取高程生成等高线：加拿大范围内优先用 NRCan HRDEM（机载 LiDAR 衍生的
     1 米地面模型，经 STAC/COG 读取），无覆盖或失败时回退 OpenTopoData（SRTM）；
  3. 按定向越野地图（ISOM/ISSprOM 简化风格）渲染成可打印的 A4 地图；
  4. 自动生成一条比赛路线：起点（三角）、检查点（圆圈+序号）、终点（双圆），
     检查点优先落在小径交汇点、建筑角、水边等真实地物上；
  5. 输出 PNG + PDF，并附一份文字版检查点说明（controls.txt）。

数据来源与许可：
  - 地物 © OpenStreetMap contributors（ODbL）
  - 高程 SRTM via OpenTopoData
注意：本工具生成的地图为训练/练习用途，未经实地勘测与制图审核，
      不是正式比赛认证地图；野外使用请遵守当地公园与土地管理规定。

用法示例：
  python orienteering_map.py --place "Pacific Spirit Park, Vancouver"
  python orienteering_map.py --lat 49.2537 --lon -123.2152 --scale 7500 --controls 8
"""

import argparse
import json
import math
import re
import random
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon, Circle, RegularPolygon
from matplotlib.collections import PatchCollection
import numpy as np
import requests
from shapely.geometry import Polygon, LineString, MultiPolygon, Point
from shapely.ops import unary_union

UA = {"User-Agent": "orienteering-map-maker/1.0 (personal project)"}
def _setup_cjk_font():
    """挑一个真有中文字形的字体（旧版只写了 Linux 字体名，Windows 上
    微软雅黑/黑体不在名单里，matplotlib 退回无中文字形的字体 → 汉字
    全是方框）。先注册常见系统字体文件，再按名查找并做覆盖自检。"""
    import matplotlib.font_manager as fm
    from matplotlib.ft2font import FT2Font
    for path in (r"C:\Windows\Fonts\simhei.ttf",
                 r"C:\Windows\Fonts\msyh.ttc",
                 r"C:\Windows\Fonts\Deng.ttf",
                 r"C:\Windows\Fonts\simsun.ttc",
                 "/System/Library/Fonts/PingFang.ttc",
                 "/System/Library/Fonts/STHeiti Medium.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        try:
            if Path(path).exists():
                fm.fontManager.addfont(path)
        except Exception:
            pass
    prefer = ["Microsoft YaHei", "SimHei", "DengXian", "SimSun",
              "PingFang SC", "STHeiti", "Noto Sans CJK SC",
              "Noto Sans CJK JP", "Source Han Sans SC"]

    def has_cjk(name):
        try:
            for f in fm.fontManager.ttflist:
                if f.name == name:
                    return FT2Font(f.fname).get_char_index(0x4E2D) != 0
        except Exception:
            pass
        return False

    available = {f.name for f in fm.fontManager.ttflist}
    chosen = next((n for n in prefer if n in available and has_cjk(n)), None)
    plt.rcParams["font.family"] = "sans-serif"
    if chosen:
        plt.rcParams["font.sans-serif"] = [chosen, "DejaVu Sans"]
        print(f"中文字体：{chosen}")
    else:
        plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
        print("警告：未找到中文字体，图上的中文可能显示为方框")


_setup_cjk_font()
plt.rcParams["axes.unicode_minus"] = False

# 版面：A4 横向，地图区 208x180mm，右侧 70mm 边栏（图例+检查点说明）
MAP_W_MM = 208
MAP_H_MM = 180
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# ---------------- 配色（定向风格，简化版 ISOM/ISSprOM） ----------------
C_FOREST   = "#D9ECCB"   # 林地（浅绿）
C_SCRUB    = "#B5D99C"   # 灌木（中绿）
C_OPEN     = "#F7E8A0"   # 开阔地/草地（黄）
C_PARK     = "#E4EFC0"   # 公园草坪（黄绿）
C_SAND     = "#F9EFC4"   # 沙地
C_WATER    = "#009EE0"   # 水体（蓝，ISOM 标准蓝）
C_BUILDING = "#333333"   # 建筑（近黑）
C_CONTOUR  = "#C08A48"   # 等高线（棕）
C_COURSE   = "#B400B4"   # 路线（品红紫，定向标准色）
C_TREE     = "#009444"   # 独立树符号（绿）

# 风格调色板：林地 ISOM（白=可跑林地，黄=开阔地，绿=植被按可跑性）
#             短距离 ISSprOM（建筑深灰，铺装面浅棕，草坪黄绿）
# 水体蓝（v6.17 改）：旧值 #009EE0 偏深、偏饱和，UBC 对照图上
# 海面压得过重。对照 GVOC 成品图采样：UBC 成品图水体主色
# (0,252,252)、Mount Seymour (12,180,255)、Silver Valley
# (35,207,253)、QE 公园 (11,249,255)——同属明亮的青蓝家族；
# 大面海水取该家族的平静浅蓝定值 #66CCF5。点状水符号
# （泉/喷泉/饮水点）仍用 C_WATER 的 ISOM 标准蓝，不随面色。
PALETTES = {
    "forest": {"forest": "#FFFFFF", "open": "#FFD873",
               "veg_slow": "#B3DFC7", "veg_walk": "#66BF8F",
               "veg_fight": "#009444", "bare_rock": "#BFBFBF",
               "under_slow": "#FFFFFF", "under_fight": "#B3DFC7",
               "scree": "#DCDCDC", "orchard": "#F2F7E4", "marsh": "#D9ECEA",
               "park": "#FFF0A0", "sand": "#F9EFC4", "water": "#66CCF5",
               "building": "#2B2B2B", "road_fill": "#FFFFFF",
               "paved": "#F2ECDC", "residential": "#F2ECDC"},
    "sprint": {"forest": "#FFFFFF", "open": "#FFC94D",
               "veg_slow": "#B3DFC7", "veg_walk": "#66BF8F",
               "veg_fight": "#009444", "bare_rock": "#BFBFBF",
               "under_slow": "#FFFFFF", "under_fight": "#B3DFC7",
               "scree": "#DCDCDC", "orchard": "#F2F7E4", "marsh": "#D9ECEA",
               "park": "#FFC94D", "sand": "#F9EFC4", "water": "#66CCF5",
               "building": "#595959", "road_fill": "#E3D0AB",
               "paved": "#EDDCB6", "residential": "#D191FF"},
}


# ---------------- 基础工具 ----------------

def geocode(place: str):
    r = requests.get("https://nominatim.openstreetmap.org/search",
                     params={"q": place, "format": "json", "limit": 1},
                     headers=UA, timeout=30)
    r.raise_for_status()
    data = r.json()
    if not data:
        raise SystemExit(f"找不到地点：{place}")
    return float(data[0]["lat"]), float(data[0]["lon"]), data[0].get("display_name", place)


class Projector:
    """以中心点为原点的本地平面投影（小范围足够准确）。

    v6.18 起投影带一个**固定的磁偏角校正** decl_deg（东偏为正）：
    全部地面坐标绕图心旋转该角，使磁北在图面上竖直——图面 +y
    即磁北方向，任意地物的图面方位 = 真方位 − 磁偏角。磁北线与
    北标仍按图面竖直绘制，但此时指的真是磁北，名副其实。

    这不是 v6.17 移除的那个用户转角功能：转角是用户随意拨的
    图面摆放角，与北向无涉，曾造成北向线脱钩出错，已整体移除
    且不恢复；磁偏角是数据驱动的物理量（按图心经纬度 + 日期
    由 WMM2025 算出，或显式指定），用户没有转角控件。
    decl_deg=0 时与 v6.17 的投影逐点相同。
    """
    def __init__(self, lat0, lon0, decl_deg=0.0):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111320.0 * math.cos(math.radians(lat0))
        self.ky = 110574.0
        self.decl = float(decl_deg)
        _a = math.radians(self.decl)
        self._cos, self._sin = math.cos(_a), math.sin(_a)

    def __call__(self, lat, lon):
        x = (lon - self.lon0) * self.kx
        y = (lat - self.lat0) * self.ky
        if self.decl:
            x, y = (x * self._cos - y * self._sin,
                    x * self._sin + y * self._cos)
        return x, y

    def inverse(self, x, y):
        if self.decl:
            x, y = (x * self._cos + y * self._sin,
                    -x * self._sin + y * self._cos)
        return self.lat0 + y / self.ky, self.lon0 + x / self.kx


def _frame_bbox(proj, half_w, half_h):
    """图框四角在经纬度上的包络。"""
    pts = [proj.inverse(sx * half_w, sy * half_h)
           for sx in (-1, 1) for sy in (-1, 1)]
    lats = [p[0] for p in pts]
    lons = [p[1] for p in pts]
    return min(lats), min(lons), max(lats), max(lons)


def fetch_osm(south, west, north, east, retries=6):
    q = f"""
    [out:json][timeout:90];
    (
      way({south},{west},{north},{east})["highway"];
      way({south},{west},{north},{east})["building"];
      way({south},{west},{north},{east})["natural"~"water|wood|scrub|heath|grassland|beach|sand|bare_rock|scree|wetland"];
      way({south},{west},{north},{east})["landuse"~"forest|grass|meadow|recreation_ground|cemetery|orchard|vineyard|farmland|construction|military|residential|commercial|retail|industrial|education|institutional|religious"];
      way({south},{west},{north},{east})["amenity"~"parking|university|school|hospital|college"];
      way({south},{west},{north},{east})["railway"~"rail|light_rail|subway|tram"];
      way({south},{west},{north},{east})["power"="line"];
      way({south},{west},{north},{east})["aerialway"];
      way({south},{west},{north},{east})["leisure"~"park|pitch|common|garden"];
      way({south},{west},{north},{east})["leisure"="swimming_pool"];
      way({south},{west},{north},{east})["golf"];
      way({south},{west},{north},{east})["waterway"];
      way({south},{west},{north},{east})["barrier"];
      way({south},{west},{north},{east})["natural"="coastline"];
      way({south},{west},{north},{east})["natural"="cliff"];
      relation({south},{west},{north},{east})["type"="multipolygon"]["natural"~"water|wood|scrub|heath|grassland|beach|sand|bare_rock|scree|wetland"];
      relation({south},{west},{north},{east})["type"="multipolygon"]["landuse"~"forest|grass|meadow|recreation_ground|cemetery|orchard|vineyard|farmland|construction|military|residential|commercial|retail|industrial|education|institutional|religious|parking"];
      relation({south},{west},{north},{east})["type"="multipolygon"]["leisure"~"park|pitch|common|garden"];
      relation({south},{west},{north},{east})["type"="multipolygon"]["waterway"="riverbank"];
      relation({south},{west},{north},{east})["type"="multipolygon"]["amenity"~"parking|university|school|hospital|college"];
      node({south},{west},{north},{east})["natural"="tree"];
      node({south},{west},{north},{east})["amenity"~"bench|drinking_water"];
      node({south},{west},{north},{east})["natural"~"spring|rock|stone"];
      node({south},{west},{north},{east})["barrier"="gate"];
      node({south},{west},{north},{east})["leisure"="picnic_table"];
      node({south},{west},{north},{east})["amenity"="fountain"];
      node({south},{west},{north},{east})["man_made"~"water_tower|tower|mast|chimney"];
      node({south},{west},{north},{east})["historic"~"monument|memorial"];
      node({south},{west},{north},{east})["man_made"~"cairn|statue"];
      node({south},{west},{north},{east})["tourism"="artwork"];
      node({south},{west},{north},{east})["power"~"tower|pole"];
      node({south},{west},{north},{east})["natural"~"peak|cave_entrance"];
    );
    out geom;
    """
    last_err = None
    for i in range(retries):
        try:
            r = requests.post(OVERPASS_URL, data={"data": q}, headers=UA, timeout=120)
            if r.status_code == 200:
                payload = r.json()
                # 完整性校验（v6.27）：Overpass 过载/超时会以
                # HTTP 200 返回「部分结果」并在 remark 里注明，
                # 旧代码照单全收——2026-11-11 Cypress 图实测
                # 疑似因此丢了大半建筑、球场被底图吞掉。出
                # 现 remark 或零要素一律按失败重试，宁可报错
                # 也不出残图。
                remark = payload.get("remark") or ""
                elements = payload.get("elements", [])
                if remark or not elements:
                    last_err = (f"部分响应（remark: {remark[:80]}）"
                                if remark else "零要素响应")
                else:
                    return elements
            else:
                last_err = f"HTTP {r.status_code}"
        except Exception as e:
            last_err = str(e)
        wait = 5 * (i + 1)
        print(f"  Overpass 第 {i+1} 次失败（{last_err}），{wait}s 后重试…")
        time.sleep(wait)
    raise SystemExit(f"Overpass 多次重试仍失败：{last_err}")


def fetch_elevation(proj, half_w, half_h, nx=44, ny=31):
    """从 OpenTopoData 取 SRTM 高程网格。"""
    xs = np.linspace(-half_w, half_w, nx)
    ys = np.linspace(-half_h, half_h, ny)
    grid = np.zeros((ny, nx))
    pts = []
    for j, y in enumerate(ys):
        for i, x in enumerate(xs):
            lat, lon = proj.inverse(x, y)
            pts.append((j, i, lat, lon))
    B = 100
    for k in range(0, len(pts), B):
        chunk = pts[k:k + B]
        locs = "|".join(f"{lat:.5f},{lon:.5f}" for _, _, lat, lon in chunk)
        r = requests.get("https://api.opentopodata.org/v1/srtm90m",
                         params={"locations": locs}, headers=UA, timeout=60)
        r.raise_for_status()
        for (j, i, _, _), res in zip(chunk, r.json()["results"]):
            e = res.get("elevation")
            grid[j, i] = 0.0 if e is None else float(e)
        print(f"  高程采样 {min(k + B, len(pts))}/{len(pts)}")
        time.sleep(1.1)  # OpenTopoData 免费额度：约 1 次/秒
    return xs, ys, grid


def _hrdem_assets(proj, half_w, half_h):
    """查询 HRDEM Mosaic 的 STAC 目录，返回 {资产名: href}（至少要有 dtm）。

    加拿大范围外或查询失败返回 None。DSM 与 DTM 尽量取自同一景，
    以保证 DSM−DTM 冠层计算时两层格网对齐。"""
    lat0, lon0 = proj.inverse(0, 0)
    if not (41.0 <= lat0 <= 84.0 and -142.0 <= lon0 <= -52.0):
        return None                      # 粗筛：HRDEM 只覆盖加拿大
    s_lat, w_lon, n_lat, e_lon = _frame_bbox(proj, half_w, half_h)
    try:
        r = requests.get(
            "https://datacube.services.geo.ca/stac/api/collections/"
            "hrdem-mosaic-1m/items",
            params={"bbox": f"{w_lon},{s_lat},{e_lon},{n_lat}", "limit": "8"},
            headers=UA, timeout=30)
        r.raise_for_status()
        feats = r.json().get("features") or []
    except Exception:
        return None
    assets = {}
    for f in feats:
        a = f.get("assets") or {}
        for name in ("dtm", "dsm"):
            href = (a.get(name) or {}).get("href")
            if href and name not in assets:
                assets[name] = href
        if "dtm" in assets and "dsm" in assets:
            break
    return assets if "dtm" in assets else None


def _hrdem_sample(href, proj, xs, ys):
    """把一个 HRDEM COG 资产双线性采样到本地网格 (xs, ys) 上；
    无 rasterio / 读取失败 / 无效值过多时返回 None。"""
    try:
        import rasterio
        from rasterio.crs import CRS
        from rasterio.transform import rowcol
        from rasterio.warp import transform as _warp_transform
        from rasterio.windows import Window
    except Exception:
        return None
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    ny, nx = len(ys), len(xs)
    lats = np.empty((ny, nx))
    lons = np.empty((ny, nx))
    for j, y in enumerate(ys):
        for i, x in enumerate(xs):
            lats[j, i], lons[j, i] = proj.inverse(x, y)
    try:
        with rasterio.Env(GDAL_HTTP_UNSAFESSL="YES",
                          GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
            with rasterio.open("/vsicurl/" + href) as ds:
                nodata = ds.nodata
                X, Y = _warp_transform(CRS.from_epsg(4326), ds.crs,
                                       lons.ravel().tolist(),
                                       lats.ravel().tolist())
                X = np.asarray(X).reshape(ny, nx)
                Y = np.asarray(Y).reshape(ny, nx)
                rows, cols = rowcol(ds.transform, X, Y)
                rows = np.asarray(rows).reshape(ny, nx)
                cols = np.asarray(cols).reshape(ny, nx)
                r0, r1 = int(rows.min()), int(rows.max())
                c0, c1 = int(cols.min()), int(cols.max())
                arr = ds.read(1, window=Window(c0, r0, c1 - c0 + 1,
                                               r1 - r0 + 1)).astype(float)
    except Exception:
        return None
    ri = rows - r0
    ci = cols - c0
    r_lo = np.clip(np.floor(ri).astype(int), 0, arr.shape[0] - 2)
    c_lo = np.clip(np.floor(ci).astype(int), 0, arr.shape[1] - 2)
    fr = ri - np.floor(ri)
    fc = ci - np.floor(ci)

    def _bad(v):
        return (v == nodata) | (v < -1000)
    bad = (_bad(arr[r_lo, c_lo]) | _bad(arr[r_lo, c_lo + 1])
           | _bad(arr[r_lo + 1, c_lo]) | _bad(arr[r_lo + 1, c_lo + 1]))
    if float(bad.mean()) > 0.35:
        return None                      # 覆盖太残缺
    grid = (arr[r_lo, c_lo] * (1 - fr) * (1 - fc)
            + arr[r_lo, c_lo + 1] * (1 - fr) * fc
            + arr[r_lo + 1, c_lo] * fr * (1 - fc)
            + arr[r_lo + 1, c_lo + 1] * fr * fc)
    if bad.any():
        grid = np.where(bad, float(np.nanmean(grid[~bad])), grid)
    return grid


def fetch_elevation_hrdem(proj, half_w, half_h):
    """加拿大 HRDEM（LiDAR 1 米 DTM）采样到本地网格；无覆盖/缺依赖/失败返回 None。

    数据：NRCan CanElevation 的 HRDEM Mosaic（机载 LiDAR 衍生，开放许可），
    经官方 STAC 目录定位 COG 瓦片，再用 rasterio（GDAL）窗口读取 + 双线性采样。
    """
    assets = _hrdem_assets(proj, half_w, half_h)
    if not assets:
        return None
    step = max(3.5, 2 * half_w / 260, 2 * half_h / 220)
    nx = int(2 * half_w / step) + 1
    ny = int(2 * half_h / step) + 1
    xs = np.linspace(-half_w, half_w, nx)
    ys = np.linspace(-half_h, half_h, ny)
    grid = _hrdem_sample(assets["dtm"], proj, xs, ys)
    if grid is None:
        return None
    return xs, ys, grid


def _sample_fine_dtm(proj, half_w, half_h, step=4.0):
    """岩石/峭壁候选提取用的细采样 HRDEM DTM（v6.20）。

    渲染高程网格步长 ~9 m，算坡度太粗；候选提取单独按
    ~4 m 步长采样（格数上限约 1000×900，超出时放大步长）。
    无 HRDEM 资产/采样失败返回 None。"""
    assets = _hrdem_assets(proj, half_w, half_h)
    if not assets:
        return None
    step = max(step, 2 * half_w / 999, 2 * half_h / 899)
    nx = int(2 * half_w / step) + 1
    ny = int(2 * half_h / step) + 1
    xs = np.linspace(-half_w, half_w, nx)
    ys = np.linspace(-half_h, half_h, ny)
    grid = _hrdem_sample(assets["dtm"], proj, xs, ys)
    if grid is None:
        return None
    return xs, ys, grid


def fetch_canopy(proj, half_w, half_h, mask_geom=None):
    """用 HRDEM 的 DSM−DTM（冠层高度模型）给植被分级，补 OSM 植被面缺失。

    原理：DSM（地表模型，含树冠顶面）减 DTM（地面模型）= 地物高度
    （CHM）。在采样格网上算 ≈30 米滑动窗口的三个结构场、高斯
    平滑后逐格定级（v6.22 起）：冠层覆盖率 C（高度 >2.5 m）、
    灌木层占比 S（0.4–2.5 m）、平均冠高 H；另以 DTM 算相对
    地势 W（≈120 m 窗口平均地面 − 本地地面，正 = 洼地/沟谷
    位）。定级表（写死，README 同步，优先级见代码处注释）：
    有植被证据 → 406 打底；闭合中低冠或灌木混杂/低矮 →
    408；灌木成层且林冠未闭合 → 407；成熟高冠、灌木信号弱
    且站在本地高位（W≤−1 m）→ 405；深洼有灌木信号的 406
    升 407；灌木盖过六成 → 409；410 候选只留给「覆盖饱和+
    低矮+灌木」三条全占的极端密林。
    注意：410 仍只是候选，最终定级
    在综合阶段（generalisation.grade_canopy_faces）按 v6.19
    规则完成——遥感结构是密度/结构证据不是通行性实测，410
    必须有佐证；本函数返回的每个面带 meta（mean_frac /
    mean_shrub / mean_height / cell_grade）。沿革：旧口径
    （≥85% 直接 410）在 McCartney 塌成单一深绿（v6.19 修）；
    v6.19–v6.21 只用覆盖率一维，BC 针叶林覆盖率普遍落在
    50–97% 一档，又塌成单一 408（用户自跑图实测绿色 93%、
    单级主导），v6.22 改用三场结构分级即针对此。
    建筑同样会产生高度差，故建筑面或城区
    用地（住宅/商业/工业/零售等，classify 后为 paved）内的格一律
    剔除，免得把居民区画成林地。返回 ([(候选类别, shapely 面,
    meta)], 状态说明)；加拿大范围外状态说明为 None（调用方
    静默跳过），区内无 DSM 时说明原因。"""
    lat0, lon0 = proj.inverse(0, 0)
    if not (41.0 <= lat0 <= 84.0 and -142.0 <= lon0 <= -52.0):
        return [], None                  # HRDEM 只覆盖加拿大
    assets = _hrdem_assets(proj, half_w, half_h)
    if not assets or "dsm" not in assets:
        return [], "该区 HRDEM 无 DSM 资产，植被仅用 OSM 数据"
    step = max(9.0, 2 * half_w / 340, 2 * half_h / 300)
    nx = int(2 * half_w / step) + 1
    ny = int(2 * half_h / step) + 1
    xs = np.linspace(-half_w, half_w, nx)
    ys = np.linspace(-half_h, half_h, ny)
    dsm = _hrdem_sample(assets["dsm"], proj, xs, ys)
    dtm = _hrdem_sample(assets["dtm"], proj, xs, ys)
    if dsm is None or dtm is None:
        return [], "HRDEM DSM/DTM 读取失败，植被仅用 OSM 数据"
    hgt = np.clip(dsm - dtm, 0.0, None)          # 冠层高度模型（CHM）
    canopy = hgt > 2.5
    shrub = (hgt >= 0.4) & (hgt <= 2.5)          # 灌木/低矮植被层
    sx = float(xs[1] - xs[0])
    sy = float(ys[1] - ys[0])
    # 结构场（v6.13 平滑化沿用）：v6.10 按 30 m 硬块统计、逐块定级，
    # 覆盖率在阈值附近时相邻块来回翻级，大范围图上呈棋盘格。
    # 改为在采样格网上算滑动窗口统计（窗口 ≈30 m），再做高斯
    # 平滑后逐格定级，面化边界随之成为有机曲线。
    # v6.22 起统计三个场：冠层覆盖率 C、灌木层占比 S、平均冠高 H
    # ——旧版只有 C，BC 针叶林 C 普遍落在 0.5–0.97 一档，整片林地
    # 塌成单一 408（McCartney 用户自跑图实测绿色 93%、单级主导）。
    win = max(1, int(round(30.0 / step)))        # 统计窗口（格）

    def _winmean(m, w=None):
        m = m.astype(np.float64)
        w = win if w is None else w
        if w <= 1:
            return m
        pad = w // 2
        mp = np.pad(m, pad, mode="edge")
        cs = np.cumsum(np.cumsum(mp, axis=0), axis=1)
        cs = np.pad(cs, ((1, 0), (1, 0)))       # cs[k] = 前 k 行之和
        hh_ = mp.shape[0] - w + 1
        ww_ = mp.shape[1] - w + 1
        out = (cs[w:w + hh_, w:w + ww_]
               - cs[:hh_, w:w + ww_]
               - cs[w:w + hh_, :ww_]
               + cs[:hh_, :ww_]) / float(w * w)
        if out.shape != (ny, nx):
            out = np.pad(out, ((0, max(0, ny - out.shape[0])),
                               (0, max(0, nx - out.shape[1]))),
                         mode="edge")[:ny, :nx]
        return out

    # 高斯平滑（可分离卷积，σ≈1 格，边缘复制填充）抹平阈值抖动
    _gk = np.exp(-0.5 * np.array([-2.0, -1.0, 0.0, 1.0, 2.0]) ** 2)
    _gk /= _gk.sum()

    def _smooth(a):
        _fp = np.pad(a, 2, mode="edge")
        _fp = np.apply_along_axis(
            lambda r: np.convolve(r, _gk, mode="same"), 1, _fp)
        _fp = np.apply_along_axis(
            lambda r: np.convolve(r, _gk, mode="same"), 0, _fp)
        return _fp[2:-2, 2:-2]

    frac = _smooth(_winmean(canopy))                       # C 冠层覆盖率
    shrb = _smooth(_winmean(shrub))                        # S 灌木层占比
    _hsum = _smooth(_winmean(np.minimum(hgt, 40.0) * canopy))
    hmean = np.where(frac > 0.02,
                     np.clip(_hsum / np.maximum(frac, 0.02), 0, 40),
                     0.0)                                  # H 平均冠高
    # W 相对地势（米）：≈120 m 窗口平均地面 − 本地地面，平滑后
    # 正值 = 洼地/沟谷位（湿、灌木旺），负值 = 凸起/山脊位（干、
    # 林下净）。DTM 同格计算，NaN 以全场均值垫（采样边缘）。
    _dtm_ok = np.where(np.isfinite(dtm), dtm,
                       float(np.nanmean(dtm)) if np.isfinite(dtm).any()
                       else 0.0)
    _win_w = max(1, int(round(120.0 / step)))
    wet = _smooth(_winmean(_dtm_ok, _win_w) - _dtm_ok)     # W 相对地势
    # 逐格定级（v6.22 写死规则，README 同步；书写顺序即优先级，
    # 后写覆盖先写。阈值经 McCartney 固定框标定：C 中位 1.00、
    # S 中位 0.00/p90 0.19、H 中位 32 m，见
    # test-output/calibrate_veg.py 与基准日志 v6.22 条）：
    #   有植被证据（C≥0.20 或 S≥0.20）→ 406 打底（结构未定型的
    #     保守慢行：遥感看得见植被、看不清林下时的对冲级）
    #   C≥0.85 且 H<18 → 408（闭合中低冠 = 幼龄/次生密林）
    #   C≥0.55 且 (S≥0.25 或 H<12) → 408（灌木混杂或低矮密林）
    #   S≥0.40 且 C<0.85 → 407（灌木成层且林冠未闭合，灌木可见）
    #   C≥0.20 且 S<0.15 且 H≥15 且 W≤−1 → 405（成熟高冠、灌木
    #     信号弱、且站在本地高位：山脊/上坡位林下最净；洼地
    #     同样结构不给白——沿岸/沟谷灌木旺是本区实勘常识，
    #     GVOC 成品图的绿与竖纹也沿沟谷分布）
    #   C≥0.97 且 H<14 且 S≥0.30 → 410 候选（仅「饱和+低矮+
    #     灌木」三条全占的极端密林；佐证/降级在综合阶段按
    #     v6.19 规则。旧口径把 C≥0.97 一律作 410 候选，本区
    #     C 中位即 1.00，候选占林地 68%、降级后全成 408——
    #     这正是 v6.19–v6.21 单级塌陷的传导路径，本版切断）
    #   S≥0.60 → 409（灌木盖过六成，通行由贴地层决定）
    #   深洼（W≥5）且有灌木信号（S≥0.10）：406 → 407（湿沟
    #     灌木带，最多升一级，封顶 407）
    #   否则不成面（地面/OSM 土地覆盖说了算，不凭空上绿）
    C, S, H, W = frac, shrb, hmean, wet
    codes = np.zeros((ny, nx), dtype=np.int32)
    codes[(C >= 0.20) | (S >= 0.20)] = 1
    codes[(C >= 0.85) & (H < 18)] = 2
    codes[(C >= 0.55) & ((S >= 0.25) | (H < 12))] = 2
    codes[(S >= 0.40) & (C < 0.85)] = 5
    codes[(C >= 0.20) & (S < 0.15) & (H >= 15) & (W <= -1.0)] = 4
    codes[(C >= 0.97) & (H < 14) & (S >= 0.30)] = 3
    codes[S >= 0.60] = 6
    codes[(codes == 1) & (W >= 5.0) & (S >= 0.10)] = 5
    if not codes.any():
        return [], "冠层分级无成片树冠，植被仅用 OSM 数据"
    # 面化：raster 行序自上而下，把格阵列上下翻转对齐本地坐标后向量化；
    # 建筑/城区掩膜也在同一格网上栅格化后逐格清零（比旧块中心判定更细）
    try:
        from rasterio.features import shapes as _rio_shapes
        from rasterio.features import rasterize as _rio_rasterize
        from rasterio.transform import Affine as _Affine
        from shapely.geometry import shape as _shape
    except Exception:
        return [], "缺少 rasterio 面化组件，植被仅用 OSM 数据"
    arr = codes[::-1, :]
    transform = _Affine(sx, 0.0, -half_w - sx / 2, 0.0, -sy,
                        -half_h + (ny - 0.5) * sy)
    if mask_geom is not None and not mask_geom.is_empty:
        try:
            _marr = _rio_rasterize([(mask_geom, 1)], out_shape=(ny, nx),
                                   transform=transform, fill=0)
            arr = np.where(_marr > 0, 0, arr)
        except Exception:
            pass
    if not arr.any():
        return [], "冠层分级无成片树冠，植被仅用 OSM 数据"
    grade = {1: "veg_slow", 2: "veg_walk", 3: "veg_fight",
             4: "forest", 5: "under_slow", 6: "under_fight"}
    frac_arr = frac[::-1, :]      # 与 arr 同行序，供逐面平均统计
    shrb_arr = shrb[::-1, :]
    hmean_arr = hmean[::-1, :]
    wet_arr = wet[::-1, :]
    out = []
    for geom, val in _rio_shapes(arr, mask=arr > 0, transform=transform):
        if int(val) not in grade:
            continue
        p = _shape(geom)
        if p.is_empty:
            continue
        p = p.simplify(max(2.0, step * 0.5))
        if not p.is_valid:
            p = p.buffer(0)
        # 轻度闭运算圆角，去掉格网阶梯边；碎面（<120 m²）丢弃
        try:
            _r = max(2.0, step * 0.35)
            p = p.buffer(_r, join_style=1).buffer(-_r, join_style=1)
            if not p.is_valid:
                p = p.buffer(0)
        except Exception:
            pass
        if not p.is_empty and p.area >= 120:
            _mf = _ms = _mh = _mw = 0.0
            try:
                _msk = _rio_rasterize([(p, 1)], out_shape=(ny, nx),
                                      transform=transform, fill=0) > 0
                if _msk.any():
                    _mf = float(frac_arr[_msk].mean())
                    _ms = float(shrb_arr[_msk].mean())
                    _mh = float(hmean_arr[_msk].mean())
                    _mw = float(wet_arr[_msk].mean())
            except Exception:
                pass
            out.append((grade[int(val)], p,
                        {"mean_frac": _mf, "mean_shrub": _ms,
                         "mean_height": _mh, "mean_wet": _mw,
                         "cell_grade": int(val)}))
    if out:
        return out, "HRDEM DSM−DTM 冠层高度"
    return [], "冠层分级无成片树冠，植被仅用 OSM 数据"


def fetch_elevation_smart(proj, half_w, half_h):
    """高程入口：HRDEM 优先，失败回退 SRTM。返回 (xs, ys, grid, source)。"""
    got = fetch_elevation_hrdem(proj, half_w, half_h)
    if got is not None:
        xs, ys, grid = got
        return xs, ys, grid, "hrdem"
    xs, ys, grid = fetch_elevation(proj, half_w, half_h)
    return xs, ys, grid, "srtm"


# ---------------- 地物分类与整理 ----------------

def way_coords(el, proj):
    geom = el.get("geometry") or []
    return [proj(g["lat"], g["lon"]) for g in geom]


def _stitch_chains(segs):
    """把首尾相接的线段拼成长链（OSM multipolygon 成员、海岸线都是分段存的）。
    点以 (a, b) 元组给出，端点按 1e-7 取整后比对。"""
    def key(p):
        return (round(p[0], 7), round(p[1], 7))

    pool = [list(s) for s in segs if s and len(s) >= 2]
    chains = []
    while pool:
        chain = pool.pop()
        changed = True
        while changed:
            changed = False
            for s in list(pool):
                if key(s[0]) == key(chain[-1]):
                    chain += s[1:]
                elif key(s[-1]) == key(chain[-1]):
                    chain += s[-2::-1]
                elif key(s[-1]) == key(chain[0]):
                    chain = s + chain[1:]
                elif key(s[0]) == key(chain[0]):
                    chain = s[::-1] + chain[1:]
                else:
                    continue
                pool.remove(s)
                changed = True
        chains.append(chain)
    return chains


def _closed_ring(chain):
    """链首尾同点（1e-7 容差）且长度足够时视为闭合环，否则返回 None。"""
    if len(chain) < 4:
        return None
    k0 = (round(chain[0][0], 7), round(chain[0][1], 7))
    k1 = (round(chain[-1][0], 7), round(chain[-1][1], 7))
    return chain if k0 == k1 else None


def _relation_polygon(rel, proj):
    """multipolygon 关系 → shapely 面：outer 成员拼环成面，inner 成员作洞扣除。"""
    outers, inners = [], []
    for m in rel.get("members", []):
        if m.get("type") != "way":
            continue
        seg = [(g["lat"], g["lon"]) for g in (m.get("geometry") or [])]
        if len(seg) < 2:
            continue
        (inners if m.get("role") == "inner" else outers).append(seg)
    polys = []
    for chain in _stitch_chains(outers):
        ring = _closed_ring(chain)
        if ring is None:
            continue
        p = Polygon([proj(lat, lon) for lat, lon in ring])
        if not p.is_valid:
            p = p.buffer(0)
        if not p.is_empty:
            polys.append(p)
    if not polys:
        return None
    poly = unary_union(polys)
    for chain in _stitch_chains(inners):
        ring = _closed_ring(chain)
        if ring is None:
            continue
        hole = Polygon([proj(lat, lon) for lat, lon in ring])
        if hole.is_valid and not hole.is_empty:
            poly = poly.difference(hole)
    return None if poly.is_empty else poly


def _perim_s(p, hw, hh):
    """图框边界上一点的周长参数（自左下角起逆时针）。"""
    x, y = p
    d = {"b": abs(y + hh), "r": abs(x - hw), "t": abs(y - hh), "l": abs(x + hw)}
    edge = min(d, key=d.get)
    if edge == "b":
        return min(max(x, -hw), hw) + hw
    if edge == "r":
        return 2 * hw + min(max(y, -hh), hh) + hh
    if edge == "t":
        return 2 * hw + 2 * hh + hw - min(max(x, -hw), hw)
    return 4 * hw + 2 * hh + hh - min(max(y, -hh), hh)


def _sea_polygons(segs_latlon, proj, half_w, half_h):
    """由海岸线推导海面：OSM 的海洋不存为面，只有 natural=coastline 线，
    约定水体在海岸线行进方向的右侧。闭合环 = 岛屿（陆地），从海面中扣除。"""
    B = Polygon([(-half_w, -half_h), (half_w, -half_h),
                 (half_w, half_h), (-half_w, half_h)])
    corners = [(2 * half_w, (half_w, -half_h)),
               (2 * half_w + 2 * half_h, (half_w, half_h)),
               (4 * half_w + 2 * half_h, (-half_w, half_h)),
               (4 * half_w + 4 * half_h, (-half_w, -half_h))]
    total_p = 4 * half_w + 4 * half_h
    land, waters = [], []
    for chain in _stitch_chains(segs_latlon):
        pts = [proj(lat, lon) for lat, lon in chain]
        if len(pts) < 2:
            continue
        if _closed_ring(chain) is not None:
            isl = Polygon(pts)
            if not isl.is_valid:
                isl = isl.buffer(0)
            if not isl.is_empty:
                land.append(isl)
            continue
        clipped = LineString(pts).intersection(B)
        lines = []
        if clipped.geom_type == "LineString":
            lines = [clipped]
        elif hasattr(clipped, "geoms"):
            lines = [g for g in clipped.geoms
                     if g.geom_type == "LineString" and len(g.coords) >= 2]
        for ls in lines:
            coords = list(ls.coords)
            if len(coords) < 2:
                # 裁剪可能产出空 LineString（海岸线恰在框边
                # 退化时）；旧代码直接 coords[0] 崩掉整图
                # （v6.27 Cypress 复现框实测）
                continue
            s0 = _perim_s(coords[0], half_w, half_h)
            s1 = _perim_s(coords[-1], half_w, half_h)
            if abs(s1 - s0) < 1e-6:
                continue
            ring = list(coords)
            span = (s0 - s1) % total_p
            # 角点必须按「自 s1 沿边框前进到 s0」的路径顺序追加：
            # 路径绕过围长原点（s=0）时，固定列表序会让环自交，
            # buffer(0) 糊出的假面再被取补集，海水便漏满全图
            # （v6.12 UBC 图实测：590 万 m² 假海面盖满校园街区）。
            on_path = [(cs, cpt) for cs, cpt in corners
                       if 0 < (cs - s1) % total_p < span]
            on_path.sort(key=lambda cc: (cc[0] - s1) % total_p)
            for _cs, cpt in on_path:
                ring.append(cpt)
            ring.append(coords[0])
            try:
                cand = Polygon(ring)
            except Exception:
                continue
            if not cand.is_valid:
                cand = cand.buffer(0)
            if cand.is_empty:
                continue
            # 水侧判定（多点投票）：沿海岸线取若干站位，各站中点沿
            # 行进方向右侧偏移 25 m 测「水应在右侧」（OSM 海岸线约定）；
            # 单点测会因局部弯曲/拼接翻段误判，多数票更稳。
            votes_in = votes_out = 0
            nseg = len(coords) - 1
            for i in range(nseg):
                if nseg > 9 and i % max(1, nseg // 9) != 0 and i != nseg - 1:
                    continue
                ax_, ay_ = coords[i]
                bx_, by_ = coords[i + 1]
                dx, dy = bx_ - ax_, by_ - ay_
                norm = math.hypot(dx, dy) or 1.0
                test = Point((ax_ + bx_) / 2 + dy / norm * 25,
                             (ay_ + by_) / 2 - dx / norm * 25)
                if not B.contains(test):
                    continue
                if cand.contains(test):
                    votes_in += 1
                else:
                    votes_out += 1
            if votes_in == 0 and votes_out == 0:
                continue
            water = cand if votes_in >= votes_out else B.difference(cand)
            if not water.is_empty:
                waters.append(water)
    out = []
    for w in waters:
        for isl in land:
            w = w.difference(isl)
        if not w.is_empty:
            out.append(w)
    return out


def _is_oob(tags):
    """禁区判定（ISOM 紫色）：施工区、军事区，以及明确标了
    禁止进入（access=no）的土地利用或休闲面。

    v6.28 收口：access=private 不再直接判禁区。四地对照实测
    （Stanley / QE / Trout Lake / BC Children）里，GVOC 成品
    图对私立学校校园、私有停车场一律按普通地面（硬地/草地）
    绘制、不涂紫；access=private 在 OSM 里只是「产权私有」
    的常态标注（学校、医院、停车场几乎全带），整面涂紫会
    把半个城区染成禁区。这类面改走 classify 正常绘制，并
    记入实勘明细的疑似禁区候选请现场确认（见 organize）。"""
    lu = tags.get("landuse", "")
    if lu in ("construction", "military"):
        return True
    if tags.get("access") == "no" \
            and (lu or tags.get("leisure")):
        return True
    return False


def _water_union_sanitised(areas, frame_area):
    """掩膜/裁切用的水面并集：剔除「假海面」多边形。

    海岸线闭合推导的海面候选里混有错误闭合（Stanley Park
    实测：4 个整框候选里 3 个把陆地也包了进去，并集覆盖全
    框 89%）。渲染端因陆地覆盖层画在其上而看不出问题，但
    等高线水面掩膜用原始并集会把 98.3% 的格网置 NaN、海岸
    图幅等高线全灭（同帧实心测：掩膜前 135 条线 → 掩膜后
    0 条）。判据：面积超过图幅 5% 的水面多边形，若包含任一
    陆地面（非 water 类）的代表点，即非真水面——真海面的
    孔洞正是陆地，陆地代表点落孔内不算被包含。小水面（湖
    泊）不参与判定，避免公园面代表点偶落湖中误杀湖泊。
    返回并集（无水面时 None）。渲染的海岸描边仍用原始
    并集，不在此列。"""
    try:
        from shapely.ops import unary_union as _uu
        land_pts = _land_rep_points(areas)
        keep = []
        for k, p in areas:
            if k != "water":
                continue
            subs = list(p.geoms) if isinstance(p, MultiPolygon) else [p]
            for q in subs:
                if not q.is_valid or q.is_empty:
                    continue
                if _is_fake_sea(q, land_pts, frame_area):
                    continue        # 假海面：整框闭合错误，弃
                keep.append(q)
        if not keep:
            return None
        return _uu(keep)
    except Exception:
        return None


def _land_rep_points(areas, extra_polys=()):
    """全部陆地面（非 water 类）的代表点，外加 extra_polys
    （如冠层面——冠层只长在陆地上，同样是陆地证据）。"""
    pts = []

    def _eat(p):
        subs = list(p.geoms) if isinstance(p, MultiPolygon) else [p]
        for q in subs:
            if q.is_valid and not q.is_empty:
                pts.append(q.representative_point())

    for k, p in areas:
        if k == "water":
            continue
        _eat(p)
    for p in extra_polys:
        _eat(p)
    return pts


def _is_fake_sea(q, land_pts, frame_area):
    """假海面判据（与 _water_union_sanitised 同口径）：面积超过
    图幅 5% 且包含任一陆地代表点。真海面包住的是海，陆地只作
    为它的孔洞存在，代表点落孔内不算被包含。"""
    return (q.area > 0.05 * frame_area and bool(land_pts)
            and any(q.contains(pt) for pt in land_pts))


def _sea_fill_map(areas, frame_area):
    """水面填充/导出的「裁海」映射（v6.31）：{id(原子多边形):
    [裁后子多边形,...]}，只含面积超过图幅 5% 的水子多边形。

    净化并集此前只用于掩膜与裁切；渲染填充用的是原始水面，
    而水层 z=1 画在林地（z=0.4）与冠层（z=0.5）之上——海岸线
    推导的错误闭合一旦整框盖住陆地，整片陆地会被刷成水蓝
    (Stanley 二轮拆解，2026-11-12：水蓝占图幅 61.8%，园内
    林地采样点全蓝）。v6.28 拆解曾误判「陆地层会盖住假海」：
    只有同为 z=1 的公园/开阔/铺地面盖得住，林地与冠层盖不住。

    修法不是整块丢弃（Stanley 实测四个海面候选全员中招：
    连形状基本正确的那个也包住了个别陆地代表点，全丢则
    真海变白），而是把每个大水面候选按「全部非水面陆地面
    的并集」裁切：假闭合被裁回真实海域，好候选只被削掉
    它误吞的陆地碎片。裁切只用面数据（海岸线贴合度高），
    不用冠层格（格边会啃食岸线）。"""
    try:
        from shapely.ops import unary_union as _uu
        land = [q for k, p in areas if k != "water"
                for q in (list(p.geoms) if isinstance(p, MultiPolygon)
                          else [p])
                if q.is_valid and not q.is_empty]
        if not land:
            return {}
        land_u = _uu(land)
        out = {}
        for k, p in areas:
            if k != "water":
                continue
            subs = list(p.geoms) if isinstance(p, MultiPolygon) else [p]
            for q in subs:
                if not q.is_valid or q.is_empty:
                    continue
                if q.area <= 0.05 * frame_area:
                    continue
                c = q.difference(land_u)
                if not c.is_valid:
                    c = c.buffer(0)
                out[id(q)] = [g for g in
                              (list(c.geoms) if isinstance(c, MultiPolygon)
                               else [c])
                              if g.is_valid and not g.is_empty]
        return out
    except Exception:
        return {}


def classify_area(tags):
    """返回地物类别名（颜色在渲染时按风格调色板决定）。"""
    nat = tags.get("natural", "")
    lu = tags.get("landuse", "")
    le = tags.get("leisure", "")
    if nat == "water" or tags.get("waterway") == "riverbank":
        return "water"
    if nat == "wetland":
        return "marsh"              # 沼泽（ISOM：浅蓝底 + 蓝线纹）
    # 高尔夫球场细分（golf=*）：球道 = 开阔地，沙坑 = 沙地；
    # 果岭/发球台已在 organize 阶段按禁区收走（v6.24），到
    # 不了这里（此处保留 open 仅作未闭合等异常情形的回退）；
    # golf=rough 不在此判（有 landuse=grass 时走下方草地规则，
    # 否则留给冠层/OSM 林地决定，避免整场一刀切）
    _golf = tags.get("golf", "")
    if _golf == "bunker":
        return "sand"
    if _golf in ("fairway", "green", "tee"):
        return "open"
    # 植被按 ISOM 可跑性分级：绿色越深 = 植被越密、越难跑
    dens = tags.get("density", "")
    if nat == "wood" or lu == "forest":
        if dens == "dense":
            return "veg_walk"      # 408 难行
        if dens == "sparse":
            return "veg_slow"      # 406 慢行
        return "forest"            # 405 易跑（白色）
    if nat == "scrub":
        # 灌木丛：一般难行（408）；标了 dense 的按不可通行（410）
        return "veg_fight" if dens == "dense" else "veg_walk"
    if nat == "heath":
        return "veg_slow"          # 石楠/矮灌木：慢行（406）
    if nat in ("bare_rock", "rock"):
        return "bare_rock"         # 裸岩（ISOM 213：灰）
    if nat == "scree":
        return "scree"             # 碎石地（浅灰）
    if nat == "grassland" or lu in ("grass", "meadow", "farmland"):
        return "open"
    if lu in ("orchard", "vineyard"):
        return "orchard"
    if le in ("park", "common", "garden") or lu in ("recreation_ground", "cemetery"):
        return "park"
    if le == "pitch":
        # 球场优先于建成区口径（v6.27 加固）：pitch 要素若
        # 同时挂了 amenity=school / landuse=education（学校
        # 操场常见），旧顺序会先命中 paved 画成米色硬地；
        # 球场本体按开阔地（草坪黄）画，学校其余地面另有
        # 要素承担。
        return "open"
    if lu == "residential":
        # 住宅用地独立成类（v6.33，Grousewoods 盲考）：短距离
        # 式样下是禁入私有地（ISSprOM 520），不能与可通行的
        # 铺装地混同；林地式样仍作建成区底色（调色板同 paved）。
        return "residential"
    if lu in ("commercial", "retail", "industrial", "education",
              "institutional", "civic_admin", "religious", "parking") \
            or tags.get("amenity") in ("parking", "university", "school",
                                       "hospital", "college"):
        return "paved"
    if nat in ("beach", "sand"):
        return "sand"
    return None


def classify_area_evidence(tags):
    """植被面的证据与可信度（v6.19 四层分离中的「可信度」层）。

    与 classify_area 同源：classify 决定画什么等级，本函数说明
    这个等级凭什么——返回 (evidence, confidence, key)，非植被
    类别返回 (None, None, None)。口径：
    - OSM 显式 density 标注 / 灌木+dense：绘图者的密度主张，
      confidence = medium（本系统无实勘数据，最高 medium）；
    - 无标注的林地：只有覆盖边界、没有密度/通行性证据，
      classify 给默认 405，evidence 写明是默认而非实测；
    - 灌木/石楠按图式定级：medium。
    key 供综合阶段识别 410 佐证（osm_scrub_dense /
    osm_density_dense，见 generalisation.CORROBORATION_KEYS）。
    """
    nat = tags.get("natural", "")
    lu = tags.get("landuse", "")
    dens = tags.get("density", "")
    if nat == "wood" or lu == "forest":
        if dens == "dense":
            return ("OSM density=dense 标注", "medium",
                    "osm_density_dense")
        if dens == "sparse":
            return ("OSM density=sparse 标注", "medium",
                    "osm_density_sparse")
        return ("OSM 林地边界，无密度/通行性标注（按无证据默认 "
                "405 白）", "medium", "osm_forest_plain")
    if nat == "scrub":
        if dens == "dense":
            return ("OSM natural=scrub + density=dense", "medium",
                    "osm_scrub_dense")
        return ("OSM natural=scrub（灌木，按图式定级）", "medium",
                "osm_scrub")
    if nat == "heath":
        return ("OSM natural=heath（矮灌木，按图式定级）",
                "medium", "osm_heath")
    return (None, None, None)


ROAD_STYLE = {
    # 类别: (套边宽, 路面宽, 套边色, 路面色, 虚线)
    "motorway": (7.0, 5.0, "#000000", "#FFFFFF", None),
    "trunk": (7.0, 5.0, "#000000", "#FFFFFF", None),
    "primary": (6.5, 4.6, "#000000", "#FFFFFF", None),
    "secondary": (6.0, 4.2, "#000000", "#FFFFFF", None),
    "tertiary": (5.5, 3.8, "#000000", "#FFFFFF", None),
    "residential": (5.0, 3.4, "#000000", "#FFFFFF", None),
    "unclassified": (5.0, 3.4, "#000000", "#FFFFFF", None),
    "service": (4.0, 2.6, "#000000", "#FFFFFF", None),
    "living_street": (4.0, 2.6, "#000000", "#E8E8E8", None),
    "pedestrian": (4.0, 2.6, "#000000", "#E8E8E8", None),
    "track": (2.4, 1.5, "#7A4E22", "#D9B98A", None),
    "path": (0.5, 0.5, "#000000", "#000000", (2.8, 1.4)),
    "footway": (0.7, 0.7, "#000000", "#000000", (5.7, 1.4)),
    "cycleway": (0.7, 0.7, "#000000", "#000000", (5.7, 1.4)),
    "bridleway": (0.7, 0.7, "#000000", "#000000", (5.7, 1.4)),
    "steps": (0.7, 0.7, "#000000", "#000000", (1.6, 1.6)),
}
PATH_CLASSES = {"path", "footway", "cycleway", "bridleway", "track", "steps"}

# 六级分类线型（v6.20）：定级规则在 generalisation.
# classify_road_level；这里只定图面表达，全部取 ISOM/
# ISSprOM 既有线型体系，不发明新颜色（⑤的灰取图面既有
# 中性灰）。格式同 ROAD_STYLE：(套边宽, 路面宽, 套边色,
# 路面色, 虚线)，单位 pt。①级不用本表（沿用 ROAD_STYLE
# 按 highway 分型的 502/503/504 道路符号）。
LEVEL_STYLE = {
    2: (2.6, 1.8, "#000000", "#FFFFFF", None),          # ②宽阔步道：窄车道式（ISOM 504 系）
    3: (0.75, 0.75, "#000000", "#000000", (5.7, 1.4)),   # ③普通小径（ISOM 505 虚线）
    4: (0.6, 0.6, "#000000", "#000000", (2.4, 1.7)),     # ④不明显小径（ISOM 506 细虚线）
    5: (0.6, 0.6, "#7F7F7F", "#7F7F7F", (2.4, 1.7)),     # ⑤可能无法通行：灰色 506 式虚线
    6: (0.6, 0.6, "#000000", "#000000", (0.8, 1.8)),     # ⑥疑似路径：点线（最弱表达）
}


def organize(elements, proj, half_w, half_h):
    areas, buildings, roads, waters_line, barriers = [], [], [], [], []
    labels = []                  # 地名注记候选（v6.32）：(x, y, 名, 优先级, 面积)
    area_meta = []               # 与 areas 平行（v6.19）：植被证据/可信度
    road_meta = []               # 与 roads 平行（v6.19）：弱标签标记

    def _add_area(kind, poly, tags=None):
        areas.append((kind, poly))
        ev = classify_area_evidence(tags) if tags \
            else (None, None, None)
        area_meta.append({"evidence": ev[0], "confidence": ev[1],
                          "key": ev[2]} if ev[0] else None)
        _nm = str(tags.get("name") or "").strip() if tags else ""
        if _nm and kind == "water" and poly.area < 800:
            _nm = ""     # 展池/小水景级水面不标注（水族馆展池实测）
        if _nm and kind in ("water", "sand", "park", "open", "marsh",
                            "orchard"):
            try:
                _subs = list(poly.geoms) if isinstance(poly, MultiPolygon) \
                    else [poly]
                _rp = max(_subs, key=lambda q: q.area).representative_point()
                _prio = {"water": 0, "sand": 1, "park": 2, "open": 2,
                         "marsh": 3, "orchard": 3}[kind]
                labels.append((_rp.x, _rp.y, _nm, _prio, float(poly.area)))
            except Exception:
                pass
    bridges, peaks = [], []
    railways, powerlines, aerialways = [], [], []
    cliffs = []              # 悬崖线（natural=cliff）
    oob = []                 # 禁区面（施工/军事/禁止进入）
    suspect_areas = []       # 疑似禁区候选（v6.25）：大块未标注开阔用地，只进实勘明细
    golf_course_polys = []   # 球场范围面（v6.28）：果岭/发球台禁区判定的容器
    golf_pending = []        # 待判定的果岭/发球台 (poly, tags)
    relations = []           # multipolygon 关系（大湖/河面/整片林地等）
    coast_segs = []          # 海岸线分段（经纬度），稍后推导海面
    pool_polys = []          # 泳池面 (poly, coords)：成片判定后统一分类
    points = []              # 点地物 (x, y, kind)：tree/bench/drinking_water
    path_lines = []          # 用于找检查点候选（小径/步道折线）
    feature_pts = []         # (x, y, 说明)
    vertex_count = {}
    for el in elements:
        if el.get("type") == "relation":
            relations.append(el)
            continue
        if el.get("type") == "node":
            tags = el.get("tags", {})
            x, y = proj(el["lat"], el["lon"])
            _nm = str(tags.get("name") or "").strip()
            if _nm:
                if tags.get("place") in ("neighbourhood", "suburb",
                                         "quarter", "locality", "village",
                                         "hamlet"):
                    labels.append((x, y, _nm, 1, 0.0))
                elif tags.get("natural") in ("beach", "cape", "bay"):
                    labels.append((x, y, _nm, 1, 0.0))
                elif tags.get("tourism") in ("attraction", "viewpoint"):
                    labels.append((x, y, _nm, 2, 0.0))
                elif tags.get("natural") in ("rock", "stone") or \
                        tags.get("historic") in ("monument", "memorial") or \
                        tags.get("man_made") in ("cairn", "statue"):
                    labels.append((x, y, _nm, 3, 0.0))
            if tags.get("natural") == "tree":
                points.append((x, y, "tree"))
                feature_pts.append((x, y, "独立树"))
            elif tags.get("amenity") == "bench":
                points.append((x, y, "bench"))
                feature_pts.append((x, y, "长凳"))
            elif tags.get("amenity") == "drinking_water":
                points.append((x, y, "drinking_water"))
                feature_pts.append((x, y, "饮水点"))
            elif tags.get("natural") == "spring":
                points.append((x, y, "spring"))
                feature_pts.append((x, y, "泉"))
            elif tags.get("natural") in ("rock", "stone"):
                points.append((x, y, "rock"))
                feature_pts.append((x, y, "巨石"))
            elif tags.get("barrier") == "gate":
                feature_pts.append((x, y, "门"))
            elif tags.get("leisure") == "picnic_table":
                points.append((x, y, "picnic_table"))
                feature_pts.append((x, y, "野餐桌"))
            elif tags.get("amenity") == "fountain":
                points.append((x, y, "fountain"))
                feature_pts.append((x, y, "喷泉"))
            elif tags.get("man_made") == "water_tower":
                points.append((x, y, "water_tower"))
                feature_pts.append((x, y, "水塔"))
            elif (tags.get("power") == "tower"
                  or tags.get("man_made") in ("tower", "mast", "chimney")) \
                    and "lighting" not in (tags.get("tower:type") or ""):
                # 照明灯杆（tower:type=lighting）不画：UBC 对照图上
                # 一排排黑色 T 实为运动场泛光灯杆（实测 21 根成排），
                # 不是 ISOM 535 显著高塔，成排出现纯属噪声（v6.17）。
                # 通讯塔/输电塔/烟囱/水塔等真正的地标照常保留。
                points.append((x, y, "tower"))
                feature_pts.append((x, y, "高塔"))
            elif tags.get("natural") == "peak":
                _m = re.match(r"\s*([\d.,]+)", str(tags.get("ele", "")))
                ele_s = _m.group(1).replace(",", "") if _m else ""
                peaks.append((x, y, ele_s, tags.get("name", "")))
                feature_pts.append((x, y, "山顶"))
            elif tags.get("natural") == "cave_entrance":
                points.append((x, y, "cave"))
                feature_pts.append((x, y, "山洞"))
            elif tags.get("historic") in ("monument", "memorial") \
                    or tags.get("man_made") in ("cairn", "statue") \
                    or tags.get("tourism") == "artwork":
                # 点状人造地标（纪念碑/石堆/雕像）：显著人造地物，
                # 可作检查点特征（2026-11-10 用户以 Engineering Cairn 为例提出）
                points.append((x, y, "landmark"))
                if tags.get("man_made") == "cairn":
                    feature_pts.append((x, y, "石堆"))
                elif tags.get("man_made") == "statue" \
                        or tags.get("tourism") == "artwork":
                    feature_pts.append((x, y, "雕像"))
                else:
                    feature_pts.append((x, y, "纪念碑"))
            continue
        if el.get("type") != "way":
            continue
        tags = el.get("tags", {})
        coords = way_coords(el, proj)
        if len(coords) < 2:
            continue
        closed = len(coords) >= 4 and coords[0] == coords[-1]
        if tags.get("natural") == "coastline":
            coast_segs.append([(g["lat"], g["lon"])
                               for g in (el.get("geometry") or [])])
            continue
        if tags.get("natural") == "cliff":
            cliffs.append(coords)
            continue
        if tags.get("aerialway"):
            aerialways.append(coords)
            continue
        if "building" in tags:
            if closed:
                poly = Polygon(coords)
                buildings.append(poly)
                cen = poly.centroid
                for vx, vy in coords[:-1]:
                    ns = "北" if vy >= cen.y else "南"
                    ew = "东" if vx >= cen.x else "西"
                    feature_pts.append((vx, vy, f"建筑{ns}{ew}角"))
            continue
        if closed and tags.get("leisure") == "swimming_pool":
            # 泳池优先于禁区判定：后院池多带 access=private，会被
            # _is_oob 以「私有+leisure」误吞成禁区面
            pool_polys.append((Polygon(coords), coords))
            continue
        if closed and _is_oob(tags):
            oob.append(Polygon(coords))
            continue
        if closed and tags.get("leisure") == "golf_course":
            # 球场范围面：本身不着色（场内地物各自绘制），
            # 只登记为 v6.28 果岭/发球台禁区判定的容器。
            golf_course_polys.append(Polygon(coords))
            continue
        if closed and tags.get("golf") in ("green", "tee"):
            # 果岭/发球台禁区判定（v6.24 立规、v6.28 收口）：
            # 只在正规球场范围内成立（UBC 大学球场，场内果岭
            # 不可踩踏）；无球场容器、且自身无 access 限制的
            # 散落果岭/发球台，多为市政投掷式小球场（QE 与
            # Stanley 的 pitch-and-putt 实测：19+18 个果岭全
            # 无 access 标注、且 OSM 里根本没有 golf_course
            # 面）——v6.24 的一刀切把整片草坪打成紫斑。判定
            # 延到容器收集齐后统一做（见 organize 尾部）。
            golf_pending.append((Polygon(coords), tags))
            continue
        if closed and tags.get("access") in ("private", "customers") \
                and (tags.get("landuse") or tags.get("leisure")):
            # v6.28：私有/顾客限入面不再涂紫（_is_oob 收口
            # 说明），按普通地面绘制，另记实勘候选请现场
            # 确认是否禁入。classify 不收的（如医院用地）
            # 仍只记候选、不绘制。
            _pp = Polygon(coords)
            suspect_areas.append((_pp, "private"))
            cls = classify_area(tags)
            if cls:
                _add_area(cls, _pp, tags)
            continue
        cls = classify_area(tags)
        if cls and closed:
            _poly = Polygon(coords)
            _add_area(cls, _poly, tags)
            # 疑似禁区候选（v6.25）：大块未标注开阔用地——
            # 无名称、无出入标注的农田/草地/草原（≥2 ha）。
            # Silver Valley 对比实测：GVOC 的两处禁区在 OSM
            # 里正是这类无标签地块，生成端无据判禁区，只能
            # 列入实勘明细请现场确认（不绘制、不改判）。
            if cls == "open" and _poly.area >= 20000 \
                    and not tags.get("name") \
                    and not tags.get("leisure") \
                    and not tags.get("golf") \
                    and (tags.get("landuse")
                         in ("farmland", "meadow", "grass")
                         or tags.get("natural") == "grassland"):
                suspect_areas.append(
                    (_poly, tags.get("landuse")
                     or tags.get("natural")))
            if cls == "water":
                for vx, vy in coords[::3]:
                    feature_pts.append((vx, vy, "水边"))
            continue
        if tags.get("railway"):
            railways.append(coords)
            continue
        if tags.get("power") == "line":
            powerlines.append(coords)
            continue
        hw = tags.get("highway")
        if hw:
            if closed and tags.get("area") == "yes":
                _add_area("paved", Polygon(coords))
                continue
            roads.append((hw, coords))
            # 弱标签标记（v6.19 核勘清单用）：小径类若无
            # surface/width/trail_visibility 任一标签，其宽度与
            # 通行性在数据里无据可查，属薄证据地物。
            # v6.20 起 road_meta 带全六级分类要用的标签子集
            # （surface/width/trail_visibility/access/
            # tracktype/sac_scale/disused/abandoned），供综合
            # 阶段 classify_road_level 定级；weak 口径不变，
            # 与六级⑥严格同集（见 generalisation 头注）。
            road_meta.append({
                "highway": hw,
                "weak": bool(hw in PATH_CLASSES and not any(
                    tags.get(t) for t in
                    ("surface", "width", "trail_visibility"))),
                "surface": tags.get("surface"),
                "width": tags.get("width"),
                "trail_visibility": tags.get("trail_visibility"),
                "access": tags.get("access"),
                "tracktype": tags.get("tracktype"),
                "sac_scale": tags.get("sac_scale"),
                "disused": tags.get("disused"),
                "abandoned": tags.get("abandoned")})
            if tags.get("bridge") in ("yes", "viaduct"):
                bridges.append(coords)
            if hw in PATH_CLASSES:
                path_lines.append(coords)
                for vx, vy in coords:
                    key = (round(vx), round(vy))
                    vertex_count[key] = vertex_count.get(key, 0) + 1
            continue
        if tags.get("waterway"):
            _interm = tags.get("intermittent") == "yes" or "seasonal" in tags
            waters_line.append((coords, _interm))
            continue
        if tags.get("barrier"):
            barriers.append((tags.get("barrier"), coords))
    # 多边形关系：大湖、河面、整片林地/公园在 OSM 里常以 multipolygon 关系存储，
    # 只读 way 会整片漏掉（例如 Deer Lake 湖面）
    for rel in relations:
        if "building" in rel.get("tags", {}):
            # 建筑也可以是 multipolygon 关系（带庭院/洞的综合体）
            poly = _relation_polygon(rel, proj)
            if poly is not None:
                subs = list(poly.geoms) if isinstance(poly, MultiPolygon) \
                    else [poly]
                for sp in subs:
                    buildings.append(sp)
                    cen = sp.centroid
                    for vx, vy in list(sp.exterior.coords)[:-1]:
                        ns = "北" if vy >= cen.y else "南"
                        ew = "东" if vx >= cen.x else "西"
                        feature_pts.append((vx, vy, f"建筑{ns}{ew}角"))
            continue
        if rel.get("tags", {}).get("leisure") == "golf_course":
            poly = _relation_polygon(rel, proj)
            if poly is not None:
                golf_course_polys.append(poly)
            continue
        if _is_oob(rel.get("tags", {})):
            poly = _relation_polygon(rel, proj)
            if poly is not None:
                oob.append(poly)
            continue
        if rel.get("tags", {}).get("access") in ("private", "customers") \
                and (rel.get("tags", {}).get("landuse")
                     or rel.get("tags", {}).get("leisure")):
            # v6.28：与 way 分支同口径——私有面正常绘制 +
            # 记实勘候选，不涂紫（学校校园多为关系面）。
            poly = _relation_polygon(rel, proj)
            if poly is not None:
                suspect_areas.append((poly, "private"))
                cls = classify_area(rel.get("tags", {}))
                if cls:
                    _add_area(cls, poly, rel.get("tags", {}))
            continue
        cls = classify_area(rel.get("tags", {}))
        if not cls:
            continue
        poly = _relation_polygon(rel, proj)
        if poly is None:
            continue
        _add_area(cls, poly, rel.get("tags", {}))
        if cls == "water":
            subs = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
            for sp in subs:
                for vx, vy in list(sp.exterior.coords)[::3]:
                    feature_pts.append((vx, vy, "水边"))
    # 海岸线推导海面（海洋在 OSM 里不是面数据）
    if coast_segs:
        for poly in _sea_polygons(coast_segs, proj, half_w, half_h):
            _add_area("water", poly)
    # 泳池分类（后判定）：孤立的真泳池是水体；成片密布的小池不是
    # 开阔水面——典型是住宅区逐户后院池被 OSM 从卫星图逐个描成
    # swimming_pool（本图幅周边 90 余个、每个 27–140 m²、间距
    # 40–80 m），逐个刷蓝会把住宅区点成蓝色斑块，成品图一律不画。
    # 判定（密度制）：以本池为中心 150 m 内（含自身）有 ≥5 个池
    # 且本池面积 ≤250 m² → 后院池区，按铺装面（建成区）画；
    # 单个面 >2500 m² 的「池」不合常理，同样不按水体。其余
    # （社区池、酒店池、水上中心的大池）仍按水体。
    if pool_polys:
        try:
            _cents = [p.centroid for p, _c in pool_polys]
            for (p, coords), cen in zip(pool_polys, _cents):
                _nb = sum(1 for q in _cents
                          if q is not cen and cen.distance(q) <= 150)
                _district = (_nb + 1 >= 5 and p.area <= 250) \
                    or p.area > 2500
                if _district:
                    _add_area("paved", p)
                else:
                    _add_area("water", p)
                    for vx, vy in coords[::3]:
                        feature_pts.append((vx, vy, "水边"))
        except Exception:
            for p, _c in pool_polys:
                _add_area("water", p)
    # 沙面不得盖住水面：潮间带沙滩多边形（如 Spanish Banks 潮滩）
    # 大半落在海里，原样填充会把海面盖成浅色斑块；只保留岸上一侧，
    # 与水面重叠 ≥92% 的纯潮滩整块丢弃。陆侧沙滩（Wreck Beach 等）
    # 与高尔夫沙坑不受影响（不与水面重叠）。
    try:
        from shapely.ops import unary_union as _sea_uu
        _waters = [p for k, p in areas if k == "water"]
        if _waters:
            _sea_all = _sea_uu(_waters)
            _fixed_areas = []
            _fixed_meta = []
            for (k, p), _m in zip(areas, area_meta):
                if k == "marsh":
                    # 沼泽/潮滩：几乎全落在海里（潮间带误标）才整块
                    # 丢弃；部分重叠的一律只保留岸上一侧（v6.17 改：
                    # v6.13 时代保留原样，横纹会越过岸线飘进海里成
                    # 孤立斑块——UBC 对照图实测；裁到岸侧后纹理贴岸）
                    try:
                        _rest = p.difference(_sea_all)
                    except Exception:
                        _rest = p
                    if _rest.is_empty or _rest.area < 0.08 * p.area:
                        continue
                    _fixed_areas.append((k, _rest))
                    _fixed_meta.append(_m)
                    continue
                if k != "sand":
                    _fixed_areas.append((k, p))
                    _fixed_meta.append(_m)
                    continue
                try:
                    _rest = p.difference(_sea_all)
                except Exception:
                    _rest = p
                if not _rest.is_empty \
                        and _rest.area >= max(20.0, 0.08 * p.area):
                    # 沙带向海一侧下延 ≤25 米压进水面之下：沙滩面
                    # （高水位线测绘）与海岸线推导的海面边缘常差几米，
                    # 两边都不着色会露出一条白缝（UBC 对照图实测）；
                    # 下延后无论谁压谁，岸线处都连续着色（v6.17）
                    try:
                        _ext = p.intersection(_sea_all) \
                            .intersection(_rest.buffer(25.0))
                        if not _ext.is_empty:
                            _rest = _rest.union(_ext)
                    except Exception:
                        pass
                    _fixed_areas.append((k, _rest))
                    _fixed_meta.append(_m)
            areas = _fixed_areas
            area_meta = _fixed_meta
    except Exception:
        pass
    # 小径与溪流交汇处（经典检查点特征）
    try:
        _wlines = [LineString(w) for w, _i in waters_line if len(w) >= 2]
        for _pl in path_lines:
            _ls = LineString(_pl)
            for _wl in _wlines:
                _inter = _ls.intersection(_wl)
                if _inter.is_empty:
                    continue
                _pts = [_inter] if _inter.geom_type == "Point" else \
                    (list(_inter.geoms) if _inter.geom_type == "MultiPoint" else [])
                for _p in _pts:
                    feature_pts.append((_p.x, _p.y, "小径与溪流交汇处"))
    except Exception:
        pass
    # 小径交汇点 = 被多条线共享或同一线上多次出现的顶点
    for coords in path_lines:
        for idx, (vx, vy) in enumerate(coords):
            if vertex_count.get((round(vx), round(vy)), 0) >= 2:
                feature_pts.append((vx, vy, "小径交汇处"))
            elif 0 < idx < len(coords) - 1:
                ax_, ay_ = coords[idx - 1]
                bx_, by_ = coords[idx + 1]
                v1 = (vx - ax_, vy - ay_)
                v2 = (bx_ - vx, by_ - vy)
                n1 = math.hypot(*v1) or 1.0
                n2 = math.hypot(*v2) or 1.0
                cosang = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
                bend = math.degrees(math.acos(cosang))
                feature_pts.append((vx, vy, "小径拐弯处" if bend > 35 else "小径旁"))
            else:
                feature_pts.append((vx, vy, "小径旁"))
    # 线状要素按图框裁剪：长 way（如 5 公里长的悬崖线）会反复进出图框，
    # 不裁剪时绘图库会把出框段用直线弦连回来，横穿图面（实测 UBC 海图：
    # 悬崖齿线顺着弦画满海面）。裁到图框后每段只画框内部分。
    try:
        from shapely.geometry import box as _box
        _frame = _box(-half_w, -half_h, half_w, half_h)

        def _clip(coords):
            if len(coords) < 2:
                return []
            try:
                g = LineString(coords).intersection(_frame)
            except Exception:
                return [coords]
            parts = list(g.geoms) if hasattr(g, "geoms") else [g]
            return [list(p.coords) for p in parts
                    if p.geom_type == "LineString" and len(p.coords) >= 2]

        _rclip = [(h, seg, m) for (h, cs), m in zip(roads, road_meta)
                  for seg in _clip(cs)]
        roads = [(h, seg) for h, seg, _m in _rclip]
        road_meta = [_m for _h, _s, _m in _rclip]
        waters_line = [(seg, i) for cs, i in waters_line
                       for seg in _clip(cs)]
        barriers = [(k, seg) for k, cs in barriers for seg in _clip(cs)]
        railways = [seg for cs in railways for seg in _clip(cs)]
        powerlines = [seg for cs in powerlines for seg in _clip(cs)]
        aerialways = [seg for cs in aerialways for seg in _clip(cs)]
        cliffs = [seg for cs in cliffs for seg in _clip(cs)]
        bridges = [seg for cs in bridges for seg in _clip(cs)]
    except Exception:
        pass
    # 果岭/发球台判定收尾（v6.28）：在球场容器内、或自身带
    # access=no/private 的 → 禁区；其余（市政小球场的散落
    # 果岭）→ 开阔地。关系型球场在关系分支里同样登记。
    for _gp, _gt in golf_pending:
        _inside = any(cp.contains(_gp.representative_point())
                      for cp in golf_course_polys)
        if _inside or _gt.get("access") in ("no", "private"):
            oob.append(_gp)
        else:
            _add_area("open", _gp, _gt)
    # 独立树抽稀（v6.28）：OSM 的 natural=tree 逐棵入库，
    # 公园里成百上千（Trout Lake 实测 724 棵），逐棵画圈
    # 满图噪声。GVOC 成品图只标显著树——按 8 m 最小间距
    # 贪心保留（成行行道树保留行列印象，密簇只留疏格）。
    if points:
        _kept, _cells = [], {}
        for _px, _py, _pk in points:
            if _pk != "tree":
                _kept.append((_px, _py, _pk))
                continue
            _cell = (int(_px // 8), int(_py // 8))
            _hit = False
            for _di in (-1, 0, 1):
                for _dj in (-1, 0, 1):
                    for _qx, _qy in _cells.get(
                            (_cell[0] + _di, _cell[1] + _dj), ()):  # noqa
                        if (_px - _qx) ** 2 + (_py - _qy) ** 2 < 64:
                            _hit = True
                            break
                    if _hit:
                        break
                if _hit:
                    break
            if not _hit:
                _kept.append((_px, _py, _pk))
                _cells.setdefault(_cell, []).append((_px, _py))
        points = _kept
    return (areas, buildings, roads, waters_line, barriers, feature_pts,
            points, railways, powerlines, cliffs, bridges, peaks,
            oob, aerialways,
            {"area_meta": area_meta, "road_meta": road_meta,
             "suspect_areas": suspect_areas, "labels": labels})


# ---------------- 自动路线生成 ----------------

DISCIPLINES = {
    # 按 IOF 竞赛规则取向：spacing=检查点最小间距（米），far=偏好长路段（路线选择）
    "sprint": {"label": "短距离 Sprint", "spacing": 50, "far": False},
    "middle": {"label": "中距离 Middle", "spacing": 100, "far": False},
    "long": {"label": "长距离 Long", "spacing": 250, "far": True},
    "relay": {"label": "接力赛 Relay", "spacing": 80, "far": False},
}


def landform_points(elev, max_n=14, full_elev=None, prom_min=1.0):
    """从高程网格提取地形检查点候选：局部高点=小丘、局部低点=凹地。
    SRTM 分辨率有限，只取显著度足够、彼此相距 200 米以上的点。

    v6.23 起加全周判读（Orienteering Mappers Int. 群内共识，
    IOF 109 口径）：小丘须「四面突出」——从丘顶向八个方向各
    走 ≈90 m，最浅一面的落差也须 ≥ prom_min（HRDEM 1 m；
    SRTM 精度有限、调用方放宽到 3 m）。最浅面不达标的不是
    小丘、是山嘴/山肩：仍进核勘清单（判读题写明），但不作
    检查点候选（调用方按 verdict["ok"] 过滤）。凹地对称：
    八个方向最浅一面的低陷须达标，否则判浅洼。
    返回 [(x, y, 描述, verdict)]，verdict = {"ok", "min_side_m",
    "prom_min"}；判读在 full_elev（未抽稀网格）上做，缺省用
    elev 本身。"""
    xs, ys, grid = elev
    g = np.nan_to_num(grid, nan=float(np.nanmean(grid)))
    ny, nx = g.shape
    R = 2
    cands = []
    for j in range(3, ny - 3):
        for i in range(3, nx - 3):
            v = g[j, i]
            win = g[j - R:j + R + 1, i - R:i + R + 1]
            ring = g[j - 3:j + 4, i - 3:i + 4]
            if v >= win.max() and v - ring.min() >= 8:
                cands.append((xs[i], ys[j], "小丘", float(v - ring.min())))
            elif v <= win.min() and ring.max() - v >= 6:
                cands.append((xs[i], ys[j], "凹地", float(ring.max() - v)))
    cands.sort(key=lambda t: -t[3])

    fxs, fys, fg = full_elev if full_elev is not None else elev
    fg = np.nan_to_num(fg, nan=float(np.nanmean(fg)))
    fny, fnx = fg.shape
    cell = min(abs(fxs[1] - fxs[0]), abs(fys[1] - fys[0])) \
        if fnx > 1 and fny > 1 else 15.0

    def _sample(x, y):
        i = int(round((x - fxs[0]) / (fxs[1] - fxs[0])))
        j = int(round((y - fys[0]) / (fys[1] - fys[0])))
        i = min(max(i, 0), fnx - 1)
        j = min(max(j, 0), fny - 1)
        return float(fg[j, i])

    def _verdict(x, y, desc):
        v = _sample(x, y)
        worst = None
        for k in range(8):
            ang = k * math.pi / 4.0
            dx, dy = math.cos(ang), math.sin(ang)
            ray = []
            t = cell
            while t <= 90.0:
                ray.append(_sample(x + dx * t, y + dy * t))
                t += cell
            if not ray:
                continue
            side = (v - min(ray)) if desc == "小丘" else (max(ray) - v)
            worst = side if worst is None else min(worst, side)
        if worst is None:
            return {"ok": True, "min_side_m": 0.0, "prom_min": prom_min}
        return {"ok": worst >= prom_min, "min_side_m": float(worst),
                "prom_min": prom_min}

    kept = []
    for x, y, d, _s in cands:
        if all(math.dist((x, y), k[:2]) >= 200 for k in kept):
            kept.append((x, y, d, _verdict(x, y, d)))
        if len(kept) >= max_n:
            break
    return kept


def gen_course(feature_pts, n_controls, seed, half_w, half_h,
               spacing=120, far=False):
    rng = random.Random(seed)
    # 去重并限制在图幅内（留边距）
    seen, pts = set(), []
    for x, y, desc in feature_pts:
        key = (round(x / 10), round(y / 10))
        if key in seen:
            continue
        if abs(x) > half_w * 0.92 or abs(y) > half_h * 0.9:
            continue
        seen.add(key)
        pts.append((x, y, desc))
    if len(pts) < n_controls + 2:
        raise SystemExit(f"可用地物点太少（{len(pts)} 个），请放大图幅或换个地点。")
    # 起点：靠近图幅中南部的点
    start = min(pts, key=lambda p: (p[0] ** 2 + (p[1] + half_h * 0.35) ** 2))
    pool = [p for p in pts if p is not start and math.dist(p[:2], start[:2]) >= 80]
    # 贪心：逐个挑离已选点不太近、离上一个点不太远的点，并按最近邻排序成环线
    chosen = []
    cur = start
    while len(chosen) < n_controls and pool:
        type_penalty = 250  # 公园图优先小径/水边点位，建筑角点位降权
        PROM = ("独立树", "巨石", "泉", "小丘", "凹地", "饮水点", "长凳",
                "野餐桌", "喷泉", "水塔", "门")

        def score(p):
            d_leg = math.dist(cur[:2], p[:2])
            d_min = min([math.dist(p[:2], c[:2]) for c in chosen] + [1e9])
            penalty = 0 if d_min >= spacing else (spacing - d_min) * 3
            tp = type_penalty if p[2].startswith("建筑") else 0
            # 显著地物优先：图例上一眼能认出的参照物才适合做检查点
            bonus = -60 if (p[2] in PROM or "交汇" in p[2]) else 0
            # 类型多样性：同种地物选得越多越降权，避免一串点全挂在同一条小径上
            same = sum(1 for c in chosen if c[2] == p[2])
            if far:  # 长距离：偏好长路段，给运动员留路线选择的空间
                return -0.8 * d_leg + penalty + tp + bonus + same * 45 + rng.uniform(0, 150)
            return d_leg + penalty + tp + bonus + same * 45 + rng.uniform(0, 60)
        nxt = min(pool, key=score)
        chosen.append(nxt)
        pool.remove(nxt)
        cur = nxt
    # 终点：起点附近 60~250m 的点；找不到就用起点本身（环形终点）
    near = [p for p in pts if p not in chosen and p is not start
            and 60 <= math.dist(p[:2], start[:2]) <= 300
            and all(math.dist(p[:2], c[:2]) >= 80 for c in chosen)]
    finish = near[0] if near else start
    # 排序优化：先最近邻，再 2-opt（含最后一段回终点），避免出现横穿全图的长腿
    def route_len(order):
        seq = [start] + order + [finish]
        return sum(math.dist(a[:2], b[:2]) for a, b in zip(seq, seq[1:]))
    order, rest = [], list(chosen)
    cur = start
    while rest:
        nxt = min(rest, key=lambda p: math.dist(cur[:2], p[:2]))
        order.append(nxt)
        rest.remove(nxt)
        cur = nxt
    improved = True
    passes = 0
    while improved and passes < 60:
        improved = False
        passes += 1
        for i in range(len(order) - 1):
            for j in range(i + 1, len(order)):
                cand = order[:i] + order[i:j + 1][::-1] + order[j + 1:]
                if route_len(cand) < route_len(order) - 1e-9:
                    order = cand
                    improved = True
    return start, order, finish


def gen_course_custom(feature_pts, user_pts, half_w, half_h,
                      start_xy=None, finish_xy=None):
    """用户自选检查点：按给定顺序成线。点位吸附到 80 米内最近的地物点，
    吸附不到就按原位置生成一个通用标记点；起点/终点可由用户指定位置
    （同样吸附到附近地物），不指定时取首尾点附近的小径点。"""
    seen, pts = set(), []
    for x, y, desc in feature_pts:
        key = (round(x / 10), round(y / 10))
        if key in seen:
            continue
        if abs(x) > half_w * 0.97 or abs(y) > half_h * 0.96:
            continue
        seen.add(key)
        pts.append((x, y, desc))
    used = set()
    controls = []
    for ux, uy in user_pts:
        if abs(ux) > half_w or abs(uy) > half_h:
            raise SystemExit("自选检查点超出了图幅范围，请把点选在紫色框内。")
        near = sorted((p for p in pts if id(p) not in used),
                      key=lambda p: math.dist(p[:2], (ux, uy)))
        pick = None
        for p in near:
            if math.dist(p[:2], (ux, uy)) <= 80:
                pick = p
                break
        if pick is None:
            controls.append((ux, uy, "标记点"))
        else:
            used.add(id(pick))
            controls.append(pick)

    def anchor(target, lo=60, hi=320):
        cand = [p for p in pts if id(p) not in used and p not in controls
                and lo <= math.dist(p[:2], target[:2]) <= hi]
        cand.sort(key=lambda p: (0 if "交汇" in p[2] else 1,
                                 math.dist(p[:2], target[:2])))
        return cand[0] if cand else None

    def snap_anchor(xy, label):
        if abs(xy[0]) > half_w or abs(xy[1]) > half_h:
            raise SystemExit(f"指定的{label}超出了图幅范围，请把点选在紫色框内。")
        near = sorted((p for p in pts if id(p) not in used and p not in controls),
                      key=lambda p: math.dist(p[:2], xy))
        for p in near:
            if math.dist(p[:2], xy) <= 80:
                used.add(id(p))
                return p
        return (xy[0], xy[1], "标记点")

    if start_xy is not None:
        start = snap_anchor(start_xy, "起点")
    else:
        start = anchor(controls[0])
        if start is None:
            sy = controls[0][1] - 130 if controls[0][1] > 0 else controls[0][1] + 130
            start = (controls[0][0] * 0.82, sy, "起点")
        else:
            used.add(id(start))
    if finish_xy is not None:
        finish = snap_anchor(finish_xy, "终点")
        if finish is start:
            finish = (finish_xy[0], finish_xy[1], "标记点")
    else:
        finish = anchor(controls[-1])
        if finish is None or finish is start:
            fy = (controls[-1][1] + 130 if controls[-1][1] < 0
                  else controls[-1][1] - 130)
            finish = (controls[-1][0] * 0.82, fy, "终点")
            if finish is start or math.dist(finish[:2], start[:2]) < 30:
                finish = start
    return start, controls, finish


# ---------------- 渲染 ----------------

def _sample_elev(xs, ys, grid, x, y):
    fx = (x - xs[0]) / (xs[-1] - xs[0]) * (len(xs) - 1)
    fy = (y - ys[0]) / (ys[-1] - ys[0]) * (len(ys) - 1)
    i = min(max(int(fx), 0), len(xs) - 2)
    j = min(max(int(fy), 0), len(ys) - 2)
    tx, ty = fx - i, fy - j
    return float(grid[j, i] * (1 - tx) * (1 - ty) + grid[j, i + 1] * tx * (1 - ty)
                 + grid[j + 1, i] * (1 - tx) * ty + grid[j + 1, i + 1] * tx * ty)


def course_climb(elev, seq_pts):
    # 沿路线每约 30m 采样高程，累加上升量（SRTM 粗略估计）
    xs, ys, grid = elev
    up, prev = 0.0, None
    for a, b in zip(seq_pts, seq_pts[1:]):
        d = math.dist(a[:2], b[:2])
        steps = max(1, int(d // 30))
        for s in range(steps + 1):
            t = s / steps
            e = _sample_elev(xs, ys, grid, a[0] + (b[0] - a[0]) * t,
                             a[1] + (b[1] - a[1]) * t)
            if prev is not None and e > prev:
                up += e - prev
            prev = e
    return up


# ---------- IOF 检查点说明表的小符号（简化摹绘官方 pictogram） ----------

def _chaikin(coords, iters=2):
    """折线平滑（切角法）：让小径/道路/溪流的线条圆润，端点不变。"""
    pts = [tuple(p) for p in coords]
    for _ in range(iters):
        if len(pts) < 3:
            break
        out = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        out.append(pts[-1])
        pts = out
    return pts


def _chaikin_ring(coords, iters=2):
    """闭合环平滑（用于面状地物边界）。"""
    pts = [tuple(p) for p in coords]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        return coords
    for _ in range(iters):
        out = []
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        pts = out
    pts.append(pts[0])
    return pts


def _smooth_grid(xs, ys, grid, up=4, sigma=2.0):
    """高程网格加密（双线性）+ 高斯平滑：等高线圆润、不再有折角与伪闭合圈。
    仅用于画等高线；爬升计算与地形识别仍用原始网格。"""
    ny, nx = grid.shape
    gx = np.linspace(0, nx - 1, (nx - 1) * up + 1)
    gy = np.linspace(0, ny - 1, (ny - 1) * up + 1)
    x0 = np.floor(gx).astype(int)
    x1 = np.minimum(x0 + 1, nx - 1)
    fx = gx - x0
    y0 = np.floor(gy).astype(int)
    y1 = np.minimum(y0 + 1, ny - 1)
    fy = gy - y0
    top = grid[np.ix_(y0, x0)] * (1 - fx) + grid[np.ix_(y0, x1)] * fx
    bot = grid[np.ix_(y1, x0)] * (1 - fx) + grid[np.ix_(y1, x1)] * fx
    G = top * (1 - fy)[:, None] + bot * fy[:, None]
    r = max(1, int(sigma * 3))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k = k / k.sum()
    G = np.pad(G, r, mode="reflect")
    G = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"), 1, G)
    G = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"), 0, G)
    return (np.linspace(xs[0], xs[-1], G.shape[1]),
            np.linspace(ys[0], ys[-1], G.shape[0]), G)


def _fence_ticks(ax, coords, step, tick):
    """栅栏符号：沿线每隔 step（地面米）画一根短刺（ISOM 524 栅栏）。"""
    pts = np.asarray(coords, dtype=float)
    if len(pts) < 2:
        return
    seg = np.hypot(*np.diff(pts, axis=0).T)
    total = float(seg.sum())
    if total < step:
        return
    d, acc = step, 0.0
    for i, L in enumerate(seg):
        while acc + L >= d and L > 0:
            t = (d - acc) / L
            p = pts[i] + (pts[i + 1] - pts[i]) * t
            v = (pts[i + 1] - pts[i]) / L
            n = np.array([-v[1], v[0]]) * tick
            ax.plot([p[0], p[0] + n[0]], [p[1], p[1] + n[1]],
                    color="black", lw=0.6, zorder=5)
            d += step
        acc += L


def _glyph_feature(sb, desc, cx, cy):
    # D 栏：检查点特征
    if desc.startswith("建筑"):
        sb.add_patch(plt.Rectangle((cx - 1.7, cy - 1.7), 3.4, 3.4,
                                   facecolor="#444444", edgecolor="none"))
    elif desc.startswith("水"):
        from matplotlib.patches import Ellipse
        sb.add_patch(Ellipse((cx, cy - 0.4), 7.0, 3.2,
                             facecolor=C_WATER, edgecolor="none"))
    elif desc == "独立树":
        sb.add_patch(Circle((cx, cy), 1.8, fill=False, edgecolor=C_TREE, lw=1.3))
        sb.add_patch(Circle((cx, cy), 0.45, facecolor=C_TREE, edgecolor="none"))
    elif desc == "长凳":
        sb.plot([cx - 2.6, cx + 2.6], [cy + 1.0, cy + 1.0], color="black", lw=1.2)
        sb.plot([cx - 2.6, cx + 2.6], [cy - 0.2, cy - 0.2], color="black", lw=1.2)
        sb.plot([cx - 1.9, cx - 1.9], [cy - 0.2, cy - 1.6], color="black", lw=1.0)
        sb.plot([cx + 1.9, cx + 1.9], [cy - 0.2, cy - 1.6], color="black", lw=1.0)
    elif desc == "饮水点":
        sb.add_patch(Circle((cx, cy - 0.3), 1.5, facecolor=C_WATER, edgecolor="none"))
        sb.add_patch(RegularPolygon((cx, cy + 1.7), 3, radius=1.1, orientation=0,
                                    facecolor=C_WATER, edgecolor="none"))
    elif desc == "泉":
        sb.add_patch(Circle((cx, cy), 1.8, fill=False, edgecolor=C_WATER, lw=1.2))
        sb.add_patch(Circle((cx, cy), 0.55, facecolor=C_WATER, edgecolor="none"))
    elif desc == "巨石":
        sb.add_patch(RegularPolygon((cx, cy + 0.2), 3, radius=2.3,
                                    facecolor="black", edgecolor="none"))
    elif desc == "小丘":
        sb.add_patch(Circle((cx, cy), 1.6, facecolor=C_CONTOUR, edgecolor="none"))
    elif desc == "凹地":
        _a = np.linspace(np.pi, 2 * np.pi, 24)
        sb.plot(cx + 2.3 * np.cos(_a), cy + 2.3 * np.sin(_a) + 1.2,
                color=C_CONTOUR, lw=1.2)
        sb.add_patch(Circle((cx, cy - 0.6), 0.5, facecolor=C_CONTOUR,
                            edgecolor="none"))
    elif desc == "门":
        sb.plot([cx - 2.2, cx - 2.2], [cy - 2.0, cy + 2.0], color="black", lw=1.3)
        sb.plot([cx + 2.2, cx + 2.2], [cy - 2.0, cy + 2.0], color="black", lw=1.3)
        sb.plot([cx - 2.2, cx + 2.2], [cy + 1.2, cy + 1.2], color="black", lw=1.1)
    elif desc == "野餐桌":
        sb.add_patch(plt.Rectangle((cx - 2.8, cy - 1.4), 5.6, 2.8, fill=False,
                                   edgecolor="black", lw=1.0))
        sb.plot([cx - 2.8, cx + 2.8], [cy, cy], color="black", lw=0.8)
    elif desc == "喷泉":
        for _ang in (0, 60, 120):
            _r = np.radians(_ang)
            sb.plot([cx - 2.2 * np.cos(_r), cx + 2.2 * np.cos(_r)],
                    [cy - 2.2 * np.sin(_r), cy + 2.2 * np.sin(_r)],
                    color=C_WATER, lw=1.0)
        sb.add_patch(Circle((cx, cy), 0.55, facecolor=C_WATER, edgecolor="none"))
    elif desc == "水塔":
        sb.add_patch(plt.Rectangle((cx - 1.4, cy - 2.2), 2.8, 3.0, fill=False,
                                   edgecolor="black", lw=1.0))
        sb.plot([cx - 2.0, cx + 2.0], [cy + 2.0, cy + 2.0], color="black", lw=1.2)
    elif desc == "标记点":
        sb.add_patch(Circle((cx, cy), 2.2, fill=False, edgecolor="black", lw=1.1))
        sb.add_patch(Circle((cx, cy), 0.6, facecolor="black", edgecolor="none"))
    else:  # 小径类：虚线
        sb.plot([cx - 4.2, cx + 4.2], [cy, cy], color="black", lw=1.2,
                linestyle=(0, (3, 2)))


def _glyph_combo(sb, desc, cx, cy):
    # F 栏：组合符号（交汇/拐弯，按 IOF 规范这两类符号就放在 F 栏）
    if "交汇" in desc:
        sb.plot([cx, cx], [cy - 2.0, cy + 2.2], color="black", lw=1.1)
        sb.plot([cx, cx - 2.1], [cy + 0.2, cy - 2.0], color="black", lw=1.1)
        sb.plot([cx, cx + 2.1], [cy + 0.2, cy - 2.0], color="black", lw=1.1)
    elif "拐弯" in desc:
        sb.plot([cx - 2.3, cx - 0.3, cx + 2.3], [cy + 1.9, cy - 1.7, cy + 0.7],
                color="black", lw=1.1)


def _glyph_flag(sb, desc, cx, cy):
    # G 栏：点旗位置
    if desc.startswith("建筑"):
        sb.add_patch(plt.Rectangle((cx - 2.3, cy - 2.3), 4.6, 4.6, fill=False,
                                   edgecolor="black", lw=0.8))
        dx = 2.3 if "东" in desc else -2.3
        dy = 2.3 if "北" in desc else -2.3
        sb.add_patch(Circle((cx + dx, cy + dy), 0.95,
                            facecolor="black", edgecolor="none"))
    elif desc.startswith("水"):
        sb.add_patch(Circle((cx, cy - 1.4), 0.95,
                            facecolor="black", edgecolor="none"))
    else:
        sb.add_patch(Circle((cx, cy), 0.95, facecolor="black", edgecolor="none"))


SIDE_POS = {"NW": (-2.3, 2.3), "N": (0, 2.3), "NE": (2.3, 2.3),
            "W": (-2.3, 0), "C": (0, 0), "E": (2.3, 0),
            "SW": (-2.3, -2.3), "S": (0, -2.3), "SE": (2.3, -2.3)}
SIDE_LABEL = {"N": "北侧", "NE": "东北侧", "E": "东侧", "SE": "东南侧",
              "S": "南侧", "SW": "西南侧", "W": "西侧", "NW": "西北侧",
              "C": "中心"}


def _glyph_flag_side(sb, side, cx, cy):
    # G 栏：按用户指定的方位画框 + 位置点
    sb.add_patch(plt.Rectangle((cx - 2.3, cy - 2.3), 4.6, 4.6, fill=False,
                               edgecolor="black", lw=0.8))
    dx, dy = SIDE_POS[side]
    sb.add_patch(Circle((cx + dx, cy + dy), 0.95,
                        facecolor="black", edgecolor="none"))


def _draw_finch_emblem(fig):
    """Finch 徽标：莓红头的小鸟（house finch）站在枝上，
    画在图幅右上角标题行，与页脚出处相对应。"""
    from matplotlib.patches import Ellipse, Circle
    from matplotlib.patches import Polygon as MplPoly
    ax = fig.add_axes([0.940, 0.922, 0.050, 0.060])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    ax.axis("off")
    green, dark, leaf = "#2E5D33", "#22482A", "#7FA663"
    red, orange, branch = "#C8433C", "#E8862E", "#7A4E22"
    ax.add_patch(MplPoly([(0.30, 0.38), (0.06, 0.14), (0.16, 0.10),
                          (0.38, 0.28)], closed=True,
                         facecolor=dark, edgecolor="none", zorder=1))
    ax.add_patch(Ellipse((0.44, 0.44), 0.62, 0.46, angle=-16,
                         facecolor=green, edgecolor="none", zorder=2))
    ax.add_patch(Ellipse((0.66, 0.50), 0.20, 0.26, angle=-16,
                         facecolor=red, edgecolor="none", alpha=0.85, zorder=3))
    ax.add_patch(Ellipse((0.40, 0.47), 0.36, 0.20, angle=-16,
                         facecolor=leaf, edgecolor="none", zorder=4))
    ax.add_patch(Circle((0.74, 0.64), 0.155,
                        facecolor=red, edgecolor="none", zorder=5))
    ax.add_patch(MplPoly([(0.875, 0.665), (1.0, 0.60), (0.865, 0.555)],
                         closed=True, facecolor=orange,
                         edgecolor="none", zorder=6))
    ax.add_patch(Circle((0.775, 0.685), 0.032,
                        facecolor="white", edgecolor="none", zorder=7))
    ax.add_patch(Circle((0.78, 0.685), 0.018,
                        facecolor="#1a1a1a", edgecolor="none", zorder=8))
    ax.plot([0.05, 0.78], [0.135, 0.075], color=branch, lw=2.6,
            solid_capstyle="round", zorder=0)
    fig.text(0.965, 0.912, "FINCH", fontsize=6.5, fontweight="bold",
             ha="center", va="top", color=green)



def _draw_cliff(ax, coords, mm):
    """悬崖一条线：黑线 + 下坡侧（行进方向右侧）齿线。"""
    if len(coords) < 2:
        return
    xs, ys = zip(*coords)
    ax.plot(xs, ys, color="black", lw=1.5, zorder=5,
            solid_capstyle="round")
    acc, nxt = 0.0, 3.5 * mm
    for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
        seg = math.dist((x1, y1), (x2, y2))
        if seg == 0:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        d = nxt - acc
        while d < seg:
            cx_, cy_ = x1 + ux * d, y1 + uy * d
            ax.plot([cx_, cx_ + uy * 1.1 * mm],
                    [cy_, cy_ - ux * 1.1 * mm],
                    color="black", lw=0.7, zorder=5)
            d += 3.5 * mm
        nxt = acc + d   # 相位必须随段推进，否则 d 变负、齿线反向喷满图面
        acc += seg


def building_draw_parts(poly):
    """建筑多边形 → (可绘制子面列表, 状态)，渲染与质检共用。

    状态按最差子面计：normal = 子面原样有效；repaired =
    有子面几何无效（OSM 环自交等），经 make_valid 修复后
    可绘；dropped = 有子面修复后仍无可绘面。旧行为是渲染
    时静默跳过无效子面——其 footprint 会露出底图颜色，
    底图为白色（405 林地/纸面）时就呈「白色建筑」，与
    其余建筑的深灰填充不一致（用户在旧版 UBC 图上指出）。
    修复后同一 footprint 按建筑色绘制，填充恢复一致；
    实在修不了的由 map_qc 告警计数，不再无声无息。"""
    subs = list(poly.geoms) if isinstance(poly, MultiPolygon) \
        else [poly]
    parts, status = [], "normal"
    for p in subs:
        if p.is_valid and not p.is_empty:
            parts.append(p)
            continue
        fixed = []
        try:
            from shapely import make_valid
            g = make_valid(p)
        except Exception:
            try:
                g = p.buffer(0)
            except Exception:
                g = None
        if g is not None and not g.is_empty:
            cand = list(g.geoms) if hasattr(g, "geoms") else [g]
            fixed = [q for q in cand
                     if q.geom_type == "Polygon" and not q.is_empty]
        if fixed:
            parts.extend(fixed)
            if status == "normal":
                status = "repaired"
        else:
            status = "dropped"
    return parts, status


def classify_building_fills(buildings):
    """建筑图斑的预期填充分类计数（map_qc 建筑填充一致性
    检查用）：normal/repaired 最终都是建筑色填充；dropped
    将在图面露底——与前两类填充不一致，需告警。"""
    counts = {"normal": 0, "repaired": 0, "dropped": 0}
    for poly in buildings:
        counts[building_draw_parts(poly)[1]] += 1
    return counts


def draw_map(out_base, title, subtitle, proj, half_w, half_h, scale,
             areas, buildings, roads, waters_line, barriers,
             elev, interval, course, codes, total_len, climb, points, style,
             c_marks=None, side_marks=None, railways=(), powerlines=(),
             cliffs=(), bridges=(), peaks=(), elev_source="srtm",
             canopy=(), oob=(), aerialways=(),
             mode="normal", score_total=None, time_limit=None,
             decl_deg=0.0, north_color="#E30613", north_lw=0.45,
             north_spacing=None, contour_pack=None, road_levels=None,
             labels=()):
    has_course = course is not None
    start, controls, finish = course if has_course else (None, [], None)
    pal = PALETTES[style]
    mm = scale / 1000.0                    # 图上 1mm 对应的地面米数
    # 幅面由「范围 × 比例尺」推导（v6.9 用户规则：选定范围整片按
    # 选定比例尺出图，不缩范围、不改比例尺，纸张随之变大；
    # 边距与侧栏宽保持 A4 版式数值，范围恰为 A4 时与旧版完全一致）
    map_w_mm = 2 * half_w * 1000.0 / scale
    map_h_mm = 2 * half_h * 1000.0 / scale
    fig_w_mm = 8 + map_w_mm + 5 + 70 + 6
    fig_h_mm = 12 + map_h_mm + 18
    fig = plt.figure(figsize=(fig_w_mm / 25.4, fig_h_mm / 25.4), dpi=300)
    ax = fig.add_axes([8 / fig_w_mm, 12 / fig_h_mm,
                       map_w_mm / fig_w_mm, map_h_mm / fig_h_mm])
    ax.set_xlim(-half_w, half_w)
    ax.set_ylim(-half_h, half_h)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.add_patch(plt.Rectangle((-half_w, -half_h), 2 * half_w, 2 * half_h,
                               facecolor="white", edgecolor="none", zorder=0))
    # 全图水面并集（冠层裁切、等高线掩膜、悬崖裁切共用）。
    # v6.28：裁切/掩膜用途走净化并集（剔除包住陆地的假海面
    # 闭合，见 _water_union_sanitised）；海岸描边在下方另有
    # 处理，不受影响。
    _water_union = _water_union_sanitised(areas, 4 * half_w * half_h)
    # v6.31：水面填充走「裁海」映射——大水面候选先按陆地面
    # 并集裁切再填充（见 _sea_fill_map）。此前填充用原始水面，
    # 水层 z=1 又在林地/冠层之上，假海整框闭合时整片陆地被
    # 刷成水蓝（Stanley 二轮拆解 2026-11-12）。
    _sea_fill = _sea_fill_map(areas, 4 * half_w * half_h)
    # 冠层植被背景层（HRDEM DSM−DTM 推算的林相分级）：只作底子，
    # OSM 已测绘的植被/土地面画在它上面、以 OSM 为准。
    # 先按水面裁切：冠层是栅格块拼面，不裁会在海岸线/湖岸以
    # 方块切进水里（UBC 对照图实测，v6.17）；陆侧边缘仍保留
    # v6.13 的平滑轮廓，裁口沿岸线走。
    for kind, poly in canopy:
        if _water_union is not None:
            try:
                poly = poly.difference(_water_union)
                if not poly.is_valid:
                    poly = poly.buffer(0)
            except Exception:
                pass
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
        for p in polys:
            if p.is_valid and not p.is_empty:
                ax.add_patch(MplPolygon(np.asarray(p.exterior.coords),
                                        closed=True, facecolor=pal[kind],
                                        edgecolor="none", zorder=0.5))
                if kind in ("under_slow", "under_fight"):
                    # 灌木层符号（ISOM 407/409）：底色上加绿色竖纹，
                    # 式样同森林禁区竖纹的画法（ hatch + 同色收口线 ）
                    ax.add_patch(MplPolygon(
                        np.asarray(p.exterior.coords), closed=True,
                        facecolor="none", edgecolor="#009444", lw=0.4,
                        hatch="||||||", zorder=0.55))
                    ax.add_patch(MplPolygon(
                        np.asarray(p.exterior.coords), closed=True,
                        facecolor="none", edgecolor="#009444", lw=0.6,
                        alpha=0.65, zorder=0.55))

    # 土地覆盖（大块先画）。未标密度的 OSM 林地（405 白）先画到冠层
    # 层之下：这类面只说明"有林"，疏密以冠层分级为准，否则整片白会
    # 把冠层绿全盖掉（BC 山区的大 wood 关系面实测达数十 km²）；其余
    # 土地覆盖照旧画在冠层之上、以 OSM 测绘为准。
    for _under in (True, False):
        for kind, poly in sorted(areas, key=lambda a: -a[1].area):
            if (kind == "forest") != _under:
                continue
            polys = list(poly.geoms) if isinstance(poly, MultiPolygon) \
                else [poly]
            for p in polys:
                if p.is_valid and not p.is_empty:
                    _draw = _sea_fill.get(id(p), [p]) \
                        if kind == "water" else [p]
                    for _rp in _draw:
                        if _rp.is_valid and not _rp.is_empty:
                            ax.add_patch(MplPolygon(
                                np.asarray(_rp.exterior.coords),
                                closed=True, facecolor=pal[kind],
                                edgecolor="none",
                                zorder=0.4 if _under else 1))
                            if kind == "residential" and style == "sprint":
                                # 禁入面收口（v6.33）：与 sprint 禁区
                                # 同系的细紫边，压在填充之上、道路
                                # 描边之下。
                                ax.add_patch(MplPolygon(
                                    np.asarray(_rp.exterior.coords),
                                    closed=True, facecolor="none",
                                    edgecolor=C_COURSE, lw=0.6,
                                    zorder=1.01))
    # 地物边界：植被界为点线（ISOM），水岸为细线——图面立刻"收口"
    # 水岸线只描「全部水面并集」的轮廓：逐个水面描边时，重叠的
    # 大水面（如海湾 natural=water 面与自建海面）的内边界会以
    # 深蓝线穿过水体（UBC 海中杂线之二，v6.17）；并集轮廓恰是
    # 水陆交界，湖中岛的内环一并描出。
    if _water_union is not None:
        _wparts = list(_water_union.geoms) \
            if isinstance(_water_union, MultiPolygon) else [_water_union]
        for _wp in _wparts:
            if not _wp.is_valid or _wp.is_empty:
                continue
            for _ring in [_wp.exterior, *_wp.interiors]:
                # 不做 Chaikin 平滑：海面多边形在图框角上是直角，
                # 平滑会把角切成大弧、斜穿海面（实测弧线横穿图角）；
                # 岸线本身节点已密，原始折线即岸线。
                _rc = list(_ring.coords)
                if len(_rc) >= 2:
                    _rx, _ry = zip(*_rc)
                    ax.plot(_rx, _ry, color="#14486E", lw=0.5,
                            alpha=0.65, zorder=2)
    for kind, poly in areas:
        if kind == "water":
            continue
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
        for p in polys:
            if not p.is_valid or p.is_empty:
                continue
            ring = _chaikin_ring(list(p.exterior.coords))
            rx, ry = zip(*ring)
            if kind == "marsh":
                ax.plot(rx, ry, color=pal["water"], lw=0.6, alpha=0.55,
                        zorder=2, linestyle=(0, (0.4, 1.8)),
                        solid_capstyle="round")
            elif kind in ("forest", "veg_slow", "veg_walk", "veg_fight",
                          "open", "park", "sand", "orchard"):
                ax.plot(rx, ry, color="#40642F", lw=0.7, alpha=0.5, zorder=2,
                        linestyle=(0, (0.4, 1.8)), solid_capstyle="round")
    # 点屏避让（v6.23，Orienteering Mappers Int.「椅子帖」共识
    # 借鉴）：散树/果园点屏不得压住等高线与点状地物——布点前
    # 建避让索引：等高线按 ≤0.6mm 间距加密登记（避让半径
    # 0.5mm），点地物按符号半径登记（一般 1.3mm、独立树
    # 1.8mm），逐点查询 3×3 邻域格。contour_pack 缺失（回退
    # matplotlib 等高线）时只有点地物避让。
    _avoid_cell = 1.8 * mm
    _avoid = {}

    def _avoid_add(x, y, r):
        _avoid.setdefault((int(x // _avoid_cell),
                           int(y // _avoid_cell)),
                          []).append((x, y, r))

    def _dot_blocked(x, y):
        ci, cj = int(x // _avoid_cell), int(y // _avoid_cell)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for ax, ay, ar in _avoid.get((ci + di, cj + dj), ()):
                    if (x - ax) ** 2 + (y - ay) ** 2 < ar * ar:
                        return True
        return False

    if contour_pack and contour_pack.get("lines"):
        for _lv, _coords in contour_pack["lines"]:
            _pts = [tuple(map(float, c)) for c in _coords]
            for (_x1, _y1), (_x2, _y2) in zip(_pts, _pts[1:]):
                _seg = math.hypot(_x2 - _x1, _y2 - _y1)
                _n = max(1, int(_seg // (0.6 * mm)))
                for _k in range(_n + 1):
                    _avoid_add(_x1 + (_x2 - _x1) * _k / _n,
                               _y1 + (_y2 - _y1) * _k / _n, 0.5 * mm)
    for _px, _py, _pk in points:
        _avoid_add(_px, _py, (1.8 if _pk == "tree" else 1.3) * mm)
    # 果园/葡萄园（ISOM 413/414：开阔地底色 + 绿色点阵）
    for kind, poly in areas:
        if kind != "orchard":
            continue
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
        for p in polys:
            if not p.is_valid or p.is_empty:
                continue
            step = 6 * mm
            minx, miny, maxx, maxy = p.bounds
            dots = [(x, y)
                    for x in np.arange(minx, maxx, step)
                    for y in np.arange(miny, maxy, step)
                    if p.contains(Point(x, y)) and not _dot_blocked(x, y)]
            if len(dots) > 6000:
                dots = dots[::2]
            for x, y in dots:
                ax.add_patch(Circle((x, y), 0.55 * mm, facecolor="#3E7A34",
                                    edgecolor="none", zorder=2, alpha=0.85))
    # 疏林点阵（ISOM/ISSprOM 402：开阔地散布树木 → 底色上加绿色圆点网屏，
    # 参照 GVOC 成品图画法；已有独立树符号处不加点，避免双重表达）
    _tree_xy = [(x, y) for x, y, k in points if k == "tree"]
    for kind, poly in areas:
        if kind not in ("park", "open"):
            continue
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
        for p in polys:
            if not p.is_valid or p.is_empty:
                continue
            if kind == "open":
                inside = sum(1 for (tx, ty) in _tree_xy
                             if p.contains(Point(tx, ty)))
                if inside < 3:
                    continue
            step = 4.2 * mm
            minx, miny, maxx, maxy = p.bounds
            dots = []
            for gx in np.arange(minx, maxx, step):
                for gy in np.arange(miny, maxy, step):
                    if not p.contains(Point(gx, gy)):
                        continue
                    if _dot_blocked(gx, gy):
                        continue
                    dots.append((gx, gy))
            if len(dots) > 5000:
                dots = dots[:: int(np.ceil(len(dots) / 5000))]
            for (gx, gy) in dots:
                ax.add_patch(Circle((gx, gy), 0.42 * mm, facecolor="none",
                                    edgecolor="#3E7A34", lw=0.5, zorder=2,
                                    alpha=0.8))
    # 沼泽纹理（ISOM 307/308：浅蓝底上加蓝色横线纹）
    for kind, poly in areas:
        if kind != "marsh":
            continue
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
        for p in polys:
            if p.is_valid and not p.is_empty:
                ax.add_patch(MplPolygon(
                    np.asarray(p.exterior.coords), closed=True,
                    facecolor="none", edgecolor=pal["water"], lw=0.3,
                    hatch="--", zorder=2))
    # 禁区（画法按图种分，v6.17 Lijian 定）：
    # 短距离 ISSprOM：实心浅紫填充——对照 GVOC UBC 成品图采样
    # 定值 #D191FF，细紫轮廓收口；森林 ISOM：紫色竖条纹——对照
    # GVOC Silver Valley 成品图图例「Out of bounds」条纹式样，
    # 条纹色取该图采样亮紫 #CC00FF，地形透出条纹间隙。
    from matplotlib.path import Path as _MplPath
    from matplotlib.patches import PathPatch as _PathPatch
    from shapely.ops import orient as _orient_poly
    for poly in oob:
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
        for p in polys:
            if not p.is_valid or p.is_empty:
                continue
            # v6.24：走廊减除后禁区可带内环（走廊孔/切口），
            # 用复合路径绘制（外环 CCW、内环 CW 的非零环绕
            # 填充会正确留孔）；此前只画外环会把走廊填回。
            _p = _orient_poly(p, sign=1.0)
            _verts, _codes = [], []
            for _ring in [_p.exterior, *_p.interiors]:
                _rc = list(_ring.coords)
                _verts.extend(_rc)
                _codes.extend([_MplPath.MOVETO]
                              + [_MplPath.LINETO] * (len(_rc) - 2)
                              + [_MplPath.CLOSEPOLY])
            _path = _MplPath(_verts, _codes)
            if style == "sprint":
                ax.add_patch(_PathPatch(
                    _path, facecolor="#D191FF",
                    edgecolor=C_COURSE, lw=0.8, zorder=2.6))
            else:
                ax.add_patch(_PathPatch(
                    _path, facecolor="none",
                    edgecolor="#CC00FF", lw=0.45,
                    hatch="||||||", zorder=2.6))
                # 收口线只描外环：走廊边缘不描线，条纹自然
                # 止于走廊（与 ISOM 禁区条纹画法一致）
                ax.add_patch(MplPolygon(
                    np.asarray(_p.exterior.coords),
                    closed=True, facecolor="none",
                    edgecolor="#CC00FF", lw=1.0, zorder=2.6))
    # 水系线（间断性水道按 ISOM 用虚线）
    for coords, _interm in waters_line:
        xs, ys = zip(*_chaikin(coords))
        kw = dict(color=pal["water"], lw=1.6, zorder=2,
                  solid_capstyle="round")
        if _interm:
            kw["linestyle"] = (0, (5, 2.5))
        ax.plot(xs, ys, **kw)
    # 等高线 + 计曲线高程注记
    def _seg_len(_cs):
        return sum(math.dist(a, b) for a, b in zip(_cs, _cs[1:]))
    xs, ys, grid = elev
    emin, emax = float(np.nanmin(grid)), float(np.nanmax(grid))
    if contour_pack is not None and contour_pack.get("lines"):
        # v6.20 地形综合：等高线已在综合阶段定稿（保形平滑/
        # 抽稀/碎线抑制/陡坡避让，见 generalisation），这里
        # 只绘制成品线；计曲线注记沿线手工放置（白描边压线，
        # 效果同 clabel 的断线注记）。
        import matplotlib.patheffects as _pe_c
        _lbl_done = {}
        _sorted = sorted(contour_pack["lines"],
                         key=lambda t: -_seg_len(t[1]))
        for _lv, _coords in contour_pack["lines"]:
            _idx = int(round(_lv / interval)) % 5 == 0
            ax.plot([p[0] for p in _coords], [p[1] for p in _coords],
                    color=C_CONTOUR, lw=0.7 if _idx else 0.4,
                    zorder=3, solid_capstyle="round",
                    solid_joinstyle="round")
        # 辅助等高线（v6.26，ISOM 103）：半距虚线，只在缓
        # 坡整线间距过宽处补形（筛选在综合阶段完成）
        for _coords in contour_pack.get("form_lines") or []:
            ax.plot([p[0] for p in _coords], [p[1] for p in _coords],
                    color=C_CONTOUR, lw=0.35, zorder=3,
                    linestyle=(0, (5, 3)), dash_capstyle="round",
                    solid_joinstyle="round")
        for _lv, _coords in _sorted:
            if int(round(_lv / interval)) % 5 != 0:
                continue
            _n = _lbl_done.get(_lv, 0)
            if _n >= 5:
                continue
            _L = _seg_len(_coords)
            if _L < 60:
                continue
            _spots = [0.5] if _L < 350 else [0.3, 0.7]
            for _f in _spots:
                if _lbl_done.get(_lv, 0) >= 5:
                    break
                _k = min(len(_coords) - 2,
                         max(1, int(len(_coords) * _f)))
                _x, _y = _coords[_k]
                _dx = _coords[_k + 1][0] - _coords[_k - 1][0]
                _dy = _coords[_k + 1][1] - _coords[_k - 1][1]
                _ang = math.degrees(math.atan2(_dy, _dx))
                if _ang > 90:
                    _ang -= 180
                elif _ang < -90:
                    _ang += 180
                ax.text(_x, _y, f"{_lv:.0f}", fontsize=6,
                        color=C_CONTOUR, rotation=_ang,
                        rotation_mode="anchor", ha="center",
                        va="center", zorder=3,
                        path_effects=[_pe_c.withStroke(
                            linewidth=2.4, foreground="white")])
                _lbl_done[_lv] = _lbl_done.get(_lv, 0) + 1
    elif emax - emin >= interval:
        levels = np.arange(math.floor(emin / interval) * interval, emax, interval)
        xs, ys, grid = _smooth_grid(xs, ys, grid)
        # 等高线不得穿水：水面下的网格点置 NaN（HRDEM/SRTM 在海面
        # 带噪声与水深值，原样出线会在海里画出细褐色闭合圈——UBC
        # 对照图实测的海中杂线，v6.17）；置 NaN 后等高线在岸线
        # 处自然终止。掩膜失败不阻断出图（回退旧行为）。
        if _water_union is not None:
            try:
                from shapely import contains_xy as _cxy
                _gx, _gy = np.meshgrid(xs, ys)
                _inw = _cxy(_water_union, _gx, _gy)
                if _inw.any():
                    grid = grid.copy()
                    grid[_inw] = np.nan
            except Exception:
                pass
        cs = ax.contour(xs, ys, grid, levels=levels, colors=[C_CONTOUR],
                        linewidths=[0.7 if int(round(l / interval)) % 5 == 0 else 0.4
                                    for l in levels], zorder=3)
        idx_levels = [l for l in levels if int(round(l / interval)) % 5 == 0]
        try:
            ax.clabel(cs, idx_levels, inline=True, fontsize=6, fmt="%d",
                      colors=[C_CONTOUR])
        except Exception:
            pass
    # 道路与小径（先套边后路面）；v6.20：六级分类线型——
    # ①级沿用 ROAD_STYLE 按 highway 分型，②–⑥级用
    # LEVEL_STYLE 覆盖（定级在综合阶段完成，见
    # generalisation.classify_road_level）。
    _lv_list = road_levels if road_levels is not None \
        else [None] * len(roads)
    for passes in (0, 1):
        for (hw, coords), _lv in zip(roads, _lv_list):
            st = LEVEL_STYLE.get(_lv) if _lv and _lv >= 2 \
                else ROAD_STYLE.get(hw)
            if not st:
                continue
            casing_w, fill_w, casing_c, fill_c, dash = st
            if style == "sprint" and fill_c == "#FFFFFF":
                fill_c = pal["road_fill"]     # 短距离图：铺装面浅棕
            xs, ys = zip(*_chaikin(coords))
            if passes == 0 and casing_w > fill_w:
                ax.plot(xs, ys, color=casing_c, lw=casing_w, zorder=4,
                        solid_capstyle="round", solid_joinstyle="round")
            elif passes == 1:
                kw = dict(color=fill_c, lw=fill_w, zorder=5,
                          solid_capstyle="round", solid_joinstyle="round")
                _dash = None if (style == "sprint" and hw == "footway"
                                 and _lv in (None, 1, 3)) \
                    else dash      # ISSprOM 人行路为实线
                if _dash:
                    kw["linestyle"] = (0, _dash)
                ax.plot(xs, ys, **kw)
    # 桥（桥面底色 + 两侧边线，ISOM 人行桥/车行桥简化）
    for coords in bridges:
        if len(coords) < 2:
            continue
        bxs, bys = zip(*_chaikin(coords))
        _deck = pal["road_fill"] if style == "sprint" else "white"
        ax.plot(bxs, bys, color=_deck, lw=max(1.2, 3.4 * 2.83465 / mm * 0.28),
                zorder=6, solid_capstyle="butt")
        try:
            _ls = LineString(coords)
            for _side in (1, -1):
                _off = _ls.offset_curve(_side * 1.8)
                _geoms = list(_off.geoms) if hasattr(_off, "geoms") else [_off]
                for _g in _geoms:
                    if len(_g.coords) >= 2:
                        ox, oy = zip(*_g.coords)
                        ax.plot(ox, oy, color="black", lw=0.55, zorder=6)
        except Exception:
            pass
    # 线状障碍：墙（粗黑线）/ 栅栏（细线带刺，ISOM 524）/ 树篱（绿线）
    for bkind, coords in barriers:
        scoords = _chaikin(coords)
        bx, by = zip(*scoords)
        if bkind == "wall":
            ax.plot(bx, by, color="black", lw=1.6, zorder=5,
                    solid_capstyle="round", solid_joinstyle="round")
        elif bkind == "hedge":
            ax.plot(bx, by, color="#3E7A34", lw=1.3, zorder=5,
                    solid_capstyle="round", solid_joinstyle="round")
        else:
            ax.plot(bx, by, color="black", lw=0.6, zorder=5,
                    solid_capstyle="round", solid_joinstyle="round")
            _fence_ticks(ax, scoords, step=3.0 * mm, tick=1.1 * mm)
    # 建筑
    if buildings:
        patches = []
        for poly in buildings:
            for p in building_draw_parts(poly)[0]:
                patches.append(MplPolygon(np.asarray(p.exterior.coords), closed=True))
        ax.add_collection(PatchCollection(
            patches, facecolor=pal["building"], zorder=6,
            edgecolor="black" if style == "sprint" else "none",
            linewidths=0.3))
    # 悬崖（ISOM 201/202 简化：黑线 + 下坡侧齿线；OSM 约定下坡在行进方向右侧）
    # 先裁掉落在水面里的部分：OSM 的 cliff 线有时沿岸伸进海里，
    # 齿线画到水面上明显是错（实测 UBC 海图，海面黑像素九成来自于此）
    # （水面并集已在图层开头统一算好，此处直接复用 _water_union）
    for coords in cliffs:
        _segs = [coords]
        if _water_union is not None and len(coords) >= 2:
            try:
                _diff = LineString(coords).difference(_water_union)
                _parts = list(_diff.geoms) if hasattr(_diff, "geoms") \
                    else [_diff]
                _segs = [list(g.coords) for g in _parts
                         if g.geom_type == "LineString"
                         and len(g.coords) >= 2]
            except Exception:
                _segs = [coords]
        for _sg in _segs:
            _draw_cliff(ax, _sg, mm)
    # 独立树（ISOM 417 突出大树）：纸面定尺寸 Ø1.6 mm。
    # v6.28 前林地图式按地面 13.5 m 直径画，纸面随比例尺
    # 漂移（1:5000 涨到 2.7 mm，又大又抢眼）；417 是选画
    # 符号、图上尺寸恒定，选画过滤在 main 的综合阶段。
    for x, y, kind in points:
        if kind == "tree":
            ax.add_patch(Circle((x, y), 0.8 * mm,
                                fill=False, edgecolor=C_TREE, lw=1.1,
                                zorder=6))
        elif kind == "tower":   # ISOM 524 高塔（简化 T 形）
            ax.plot([x - 0.9 * mm, x + 0.9 * mm], [y + 1.0 * mm, y + 1.0 * mm],
                    color="black", lw=1.1, zorder=6)
            ax.plot([x, x], [y - 1.1 * mm, y + 1.0 * mm],
                    color="black", lw=1.1, zorder=6)
        elif kind == "spring":
            ax.add_patch(Circle((x, y), 0.55 * mm, fill=False,
                                edgecolor=C_WATER, lw=1.1, zorder=6))
            ax.add_patch(Circle((x, y), 0.18 * mm, facecolor=C_WATER,
                                edgecolor="none", zorder=6))
        elif kind == "rock":
            ax.add_patch(RegularPolygon((x, y), 3, radius=0.85 * mm,
                                        facecolor="black", edgecolor="none",
                                        zorder=6))
        elif kind == "bench":   # 长凳：小黑矩形
            ax.add_patch(plt.Rectangle((x - 0.9 * mm, y - 0.3 * mm),
                                       1.8 * mm, 0.6 * mm, facecolor="black",
                                       edgecolor="none", zorder=6))
        elif kind == "drinking_water":   # 饮水点：蓝点
            ax.add_patch(Circle((x, y), 0.55 * mm, facecolor=C_WATER,
                                edgecolor="none", zorder=6))
        elif kind == "fountain":   # 喷泉：蓝环 + 心点
            ax.add_patch(Circle((x, y), 0.7 * mm, fill=False,
                                edgecolor=C_WATER, lw=1.0, zorder=6))
            ax.add_patch(Circle((x, y), 0.2 * mm, facecolor=C_WATER,
                                edgecolor="none", zorder=6))
        elif kind == "picnic_table":   # 野餐桌：棕色矩形框
            ax.add_patch(plt.Rectangle((x - 0.8 * mm, y - 0.5 * mm),
                                       1.6 * mm, 1.0 * mm, fill=False,
                                       edgecolor="#5A4632", lw=0.9, zorder=6))
        elif kind == "cave":   # 山洞：棕色 ∧ 形（ISOM 山洞简化）
            ax.plot([x - 0.85 * mm, x, x + 0.85 * mm],
                    [y - 0.55 * mm, y + 0.65 * mm, y - 0.55 * mm],
                    color=C_CONTOUR, lw=1.0, zorder=6,
                    solid_capstyle="round", solid_joinstyle="round")
        elif kind == "water_tower":   # 水塔：T 形 + 顶部水箱圈
            ax.plot([x - 0.9 * mm, x + 0.9 * mm], [y + 0.6 * mm, y + 0.6 * mm],
                    color="black", lw=1.1, zorder=6)
            ax.plot([x, x], [y - 1.1 * mm, y + 0.6 * mm],
                    color="black", lw=1.1, zorder=6)
            ax.add_patch(Circle((x, y + 1.15 * mm), 0.5 * mm, fill=False,
                                edgecolor="black", lw=0.9, zorder=6))
        elif kind == "landmark":   # 纪念碑/石堆/雕像：显著人造地物（黑方柱）
            ax.add_patch(plt.Rectangle((x - 0.45 * mm, y - 0.55 * mm),
                                       0.9 * mm, 1.1 * mm, facecolor="black",
                                       edgecolor="none", zorder=6))
    # 山顶/高程点（黑点 + 高程注记，ISOM 技术符号）
    for _px, _py, _ele, _nm in peaks:
        ax.add_patch(Circle((_px, _py), 0.38 * mm, facecolor="black",
                            edgecolor="none", zorder=8))
        if _ele:
            ax.text(_px + 1.1 * mm, _py, _ele, fontsize=5.5, va="center",
                    color="black", zorder=8)
        if _nm:
            ax.text(_px + 1.1 * mm, _py - (2.4 * mm if _ele else 0.0), _nm,
                    fontsize=6, va="center", color="black", zorder=8)
    # 铁路（ISOM 509：黑线 + 白色分段）
    for coords in railways:
        if len(coords) < 2:
            continue
        xs, ys = zip(*coords)
        ax.plot(xs, ys, color="black", lw=1.7, zorder=5,
                solid_capstyle="butt")
        ax.plot(xs, ys, color="white", lw=1.0, zorder=5,
                linestyle=(0, (4.2, 4.2)), solid_capstyle="butt")
    # 输电线（ISOM 510：细黑线 + 等距横杆示意杆塔位置）
    for coords in powerlines:
        if len(coords) < 2:
            continue
        pts = _chaikin(coords)
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color="black", lw=0.45, zorder=5)
        acc, nxt = 0.0, 7 * mm
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            seg = math.dist((x1, y1), (x2, y2))
            if seg == 0:
                continue
            ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
            d = nxt - acc
            while d < seg:
                cx_, cy_ = x1 + ux * d, y1 + uy * d
                ax.plot([cx_ - uy * 1.1 * mm, cx_ + uy * 1.1 * mm],
                        [cy_ + ux * 1.1 * mm, cy_ - ux * 1.1 * mm],
                        color="black", lw=0.7, zorder=5)
                d += 7 * mm
            nxt = acc + d   # 同悬崖：相位随段推进，防止横杆反向喷洒
            acc += seg
    # 索道/缆车（ISOM 511：黑线 + 等距短垂线示意）
    for coords in aerialways:
        if len(coords) < 2:
            continue
        pts = _chaikin(coords)
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color="black", lw=0.7, zorder=5)
        acc, nxt = 0.0, 7 * mm
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            seg = math.dist((x1, y1), (x2, y2))
            if seg == 0:
                continue
            ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
            d = nxt - acc
            while d < seg:
                cx_, cy_ = x1 + ux * d, y1 + uy * d
                ax.plot([cx_ - uy * 1.0 * mm, cx_ + uy * 1.0 * mm],
                        [cy_ + ux * 1.0 * mm, cy_ - ux * 1.0 * mm],
                        color="black", lw=0.7, zorder=5)
                d += 7 * mm
            nxt = acc + d   # 同输电线修法：相位随段推进，防止垂线反向喷洒
            acc += seg
    # 磁北线（ISOM 601：林地图间距代表地面 300 米；短距离图上
    # 25mm；实图惯例不带箭头）。投影已按磁偏角校正（v6.18）：
    # 图面竖直 = 磁北，是 WMM2025 算出来的竖直，不是把竖直
    # 定义成磁北。颜色/线宽/间距可调，默认值 = Lijian 定版的
    # 红色家规矩（#E30613、0.45pt、现行间距）。
    if north_spacing:
        spacing = (north_spacing if style == "forest"
                   else north_spacing * mm)
    else:
        spacing = 300.0 if style == "forest" else 25 * mm
    nx0 = math.ceil(-half_w / spacing)
    for k in range(nx0, int(half_w // spacing) + 1):
        x = k * spacing
        ax.plot([x, x], [-half_h, half_h], color=north_color,
                lw=north_lw, alpha=0.55, zorder=7)
    # ---- 地名注记（v6.32）----
    # OSM 名称：水体名优先，其次地点/海滩/海角名、公园与开阔
    # 地名，最后是带名字的显著点地物。成品图（GVOC 等）靠地
    # 名帮读者定位，生成图此前几乎不印地名（Stanley 二轮拆
    # 解差距③，Lijian 2026-11-12 批准排期）。同名去重（保
    # 优先级高、面积大者）；按优先级贪心放置，文本框互撞
    # 者跳过；白描边保证压线可读；注记不旋转（定向惯例）。
    if labels:
        import matplotlib.patheffects as _pe
        _frame_a = 4 * half_w * half_h
        _best = {}
        for _lx, _ly, _nm2, _prio, _la in labels:
            _cur = _best.get(_nm2)
            if _cur is None or (_prio, -_la) < (_cur[3], -_cur[4]):
                _best[_nm2] = (_lx, _ly, _nm2, _prio, _la)
        _placed = []
        _n_lab = 0
        for _lx, _ly, _nm2, _prio, _la in sorted(
                _best.values(), key=lambda t: (t[3], -t[4])):
            if _n_lab >= 40:
                break
            if _prio >= 2 and _la and \
                    _la < max(1200.0, 0.0004 * _frame_a):
                continue        # 小杂地块不标注，免图面碎
            if abs(_lx) > half_w - 3 * mm or abs(_ly) > half_h - 3 * mm:
                continue
            _fs = 7.0 if _prio <= 1 else 6.0
            _fmm = _fs * 25.4 / 72.0
            _w = sum(_fmm * (1.0 if ord(c) > 0x2E7F else 0.52)
                     for c in _nm2) * mm
            _h = _fmm * 1.3 * mm
            _box = (_lx - _w / 2 - 0.8 * mm, _ly - _h / 2 - 0.5 * mm,
                    _lx + _w / 2 + 0.8 * mm, _ly + _h / 2 + 0.5 * mm)
            if any(_box[0] < b[2] and _box[2] > b[0] and
                   _box[1] < b[3] and _box[3] > b[1] for b in _placed):
                continue
            _placed.append(_box)
            ax.text(_lx, _ly, _nm2, fontsize=_fs, ha="center",
                    va="center", color="#1a1a1a", zorder=8.6,
                    path_effects=[_pe.withStroke(linewidth=2.2,
                                                 foreground="white",
                                                 alpha=0.85)])
            _n_lab += 1
    # ---- 路线 ----
    # 符号尺寸依据 ISOM 2017-2 §3.7（林地，基准 1:15000）与 ISSprOM 2019-2
    # （短距离，基准 1:4000）：尺寸以基准比例尺的毫米数定义，放大比例尺时
    # 等比放大——等价于地面覆盖尺寸恒定（林地检查点圆直径恒为 75 米）。
    if style == "sprint":   # 圆 Ø6mm / 三角边 7mm / 终点 Ø5+7mm（@1:4000）
        r_circ, r_tri, r_fin, enl = 12.0, 16.2, (10.0, 14.0), 4000 / scale
    else:                   # 圆 Ø5mm / 三角边 6mm / 终点 Ø4+6mm（@1:15000）
        r_circ, r_tri, r_fin, enl = 37.5, 52.0, (30.0, 45.0), 15000 / scale
    lw_c = 0.35 * enl * 2.835        # 线宽 0.35mm（基准）→ 磅
    num_pt = min(44.0, 16.2 * enl)   # 点号高 4.0mm（基准）、非粗体、朝北
    if has_course:
        seq = [start] + controls + [finish]
        score = (mode == "score")
        if not score:   # 积分赛无固定顺序，不画连接线（Score-O 惯例）
            for a, b in zip(seq, seq[1:]):
                ax.plot([a[0], b[0]], [a[1], b[1]], color=C_COURSE,
                        lw=lw_c, zorder=8)
        for i, (x, y, _) in enumerate(controls, 1):
            ax.add_patch(Circle((x, y), r_circ, fill=False, edgecolor=C_COURSE,
                                lw=lw_c, zorder=9))
            # 普通模式标序号；积分赛标检查点代码（分值由代码派生）
            label = str(codes[i - 1]) if score else str(i)
            ax.text(x + r_circ + 1.0 * mm, y + r_circ * 0.45, label,
                    color=C_COURSE, fontsize=num_pt, zorder=10,
                    ha="left", va="bottom")
        sx, sy, _ = start
        if score:
            ang = math.pi / 2   # 积分赛无「第一检查点」，三角朝北
        else:
            ang = math.atan2(controls[0][1] - sy,
                             controls[0][0] - sx) if controls else 0
        # ISOM 701：起点三角形的一个顶点必须指向第一个检查点
        tri = [(sx + r_tri * math.cos(ang + k * 2 * math.pi / 3),
                sy + r_tri * math.sin(ang + k * 2 * math.pi / 3)) for k in range(3)]
        ax.add_patch(MplPolygon(tri, closed=True, fill=False,
                                edgecolor=C_COURSE, lw=lw_c, zorder=9))
        fx, fy, _ = finish
        ax.add_patch(Circle((fx, fy), r_fin[0], fill=False, edgecolor=C_COURSE, lw=lw_c, zorder=9))
        ax.add_patch(Circle((fx, fy), r_fin[1], fill=False, edgecolor=C_COURSE, lw=lw_c, zorder=9))
    # 图框
    ax.add_patch(plt.Rectangle((-half_w, -half_h), 2 * half_w, 2 * half_h,
                               fill=False, edgecolor="black", lw=1.4, zorder=11))
    # 比例尺 0-300m（图内左下）
    sb_y = -half_h + 14 * mm
    sb_x0 = -half_w + 12 * mm
    seg = 100.0
    for i in range(3):
        ax.add_patch(plt.Rectangle((sb_x0 + i * seg, sb_y), seg, 1.6 * mm,
                                   facecolor="black" if i % 2 == 0 else "white",
                                   edgecolor="black", lw=0.6, zorder=12))
        ax.text(sb_x0 + i * seg, sb_y + 2.6 * mm, str(i * 100), fontsize=7,
                ha="center", zorder=12)
    ax.text(sb_x0 + 3 * seg, sb_y + 2.6 * mm, "300 m", fontsize=7, ha="center", zorder=12)
    # ================= 右侧边栏（单位：mm） =================
    sb = fig.add_axes([(13 + map_w_mm) / fig_w_mm, 12 / fig_h_mm,
                       70 / fig_w_mm, map_h_mm / fig_h_mm])
    sb.set_xlim(0, 70)
    sb.set_ylim(0, map_h_mm)
    _top = map_h_mm          # 信息块文字锚点（距侧栏顶的相对位置）
    sb.axis("off")

    def divider(y):
        sb.plot([0, 70], [y, y], color="#999999", lw=0.7)

    # 紧凑信息块（v6.3 按用户标注：侧栏只留这一块，缩小、上移；
    # 说明表与图例不再印到图上，说明表在网页右侧面板填写/修改）
    style_name = "短距离 ISSprOM 2019-2" if style == "sprint" else "林地 ISOM 2017-2"
    sb.text(0, _top - 1, f"比例尺 1:{scale}", fontsize=12.5, fontweight="bold",
            va="top")
    sb.text(0, _top - 8.5, f"等高距 {interval:g} 米 · {style_name}（简化）",
            fontsize=7.8, va="top", color="#333333")
    # 磁偏角如实表述（v6.18）：投影按此角校正，图面竖直即磁北
    sb.text(0, _top - 13.5,
            f"磁偏角 {decl_deg:+.1f}° · 磁北线竖直（磁北）",
            fontsize=7.8, va="top", color="#333333")
    if has_course and mode == "score":
        _sline = (f"积分赛 · {len(controls)} 个检查点"
                  f" · 总分 {score_total or 0} 分")
        if time_limit:
            _sline += f" · 限时 {time_limit} 分钟"
        sb.text(0, _top - 18.5, _sline,
                fontsize=7.8, va="top", color="#333333")
    elif has_course:
        sb.text(0, _top - 18.5,
                f"路线全长 约 {total_len:.0f} 米 · 爬升 约 {climb:.0f} 米"
                f" · {len(controls)} 个检查点",
                fontsize=7.8, va="top", color="#333333")
    else:
        sb.text(0, _top - 18.5, "无路线（底图）", fontsize=7.8, va="top",
                color="#333333")
    divider(_top - 22.5)

    # （说明表与图例已按用户要求从图面移除，见上方紧凑信息块）

    # 磁北方向标（无框，置于地图内右上角；红灰箭头 + 绿 N，
    # 白色描边打底保证在城区图上可读。投影已按磁偏角校正
    # （v6.18），箭头竖直朝上即磁北，与磁北线同向）
    import matplotlib.patheffects as _pe2
    _ex = half_w - 9 * mm
    _tip = half_h - 5 * mm
    _sh = _tip - 10.5 * mm          # 箭头肩部高
    _nt = _tip - 7.5 * mm           # 箭头下凹点
    _hw = 2.9 * mm                  # 箭头半宽

    ax.add_patch(MplPolygon([(_ex, _tip + 0.8 * mm),
                             (_ex - _hw - 0.9 * mm, _sh - 0.8 * mm),
                             (_ex, _nt),
                             (_ex + _hw + 0.9 * mm, _sh - 0.8 * mm)],
                            closed=True, facecolor="white",
                            edgecolor="none", zorder=12))
    ax.add_patch(MplPolygon([(_ex, _tip), (_ex - _hw, _sh),
                             (_ex, _nt)],
                            closed=True, facecolor="#E30613",
                            edgecolor="none", zorder=13))
    ax.add_patch(MplPolygon([(_ex, _tip), (_ex + _hw, _sh),
                             (_ex, _nt)],
                            closed=True, facecolor="#C9C9C9",
                            edgecolor="none", zorder=13))
    _ol = [(_ex, _tip), (_ex + _hw, _sh), (_ex, _nt),
           (_ex - _hw, _sh), (_ex, _tip)]
    ax.plot([p[0] for p in _ol], [p[1] for p in _ol], color="#666666",
            lw=0.6, zorder=14)
    ax.text(_ex, _sh - 1.6 * mm, "N", fontsize=13.5, fontweight="bold",
            ha="center", va="top", color="#009444", zorder=14,
            rotation_mode="anchor",
            path_effects=[_pe2.withStroke(linewidth=3.0,
                                          foreground="white")])
    # 页脚（图面不再印标题与徽标，v6.3 按用户标注）
    fig.text(0.99, 0.018,
             "Training map - auto-generated, not field-checked. "
             "Data: (c) OpenStreetMap contributors (ODbL); elevation: "
             + ("HRDEM (NRCan LiDAR DTM, Open Government Licence - Canada)."
                if elev_source == "hrdem" else "SRTM via OpenTopoData."),
             fontsize=7, ha="right", color="#666666")
    fig.savefig(f"{out_base}.png", dpi=300)
    fig.savefig(f"{out_base}.pdf")
    plt.close(fig)


# ---------------- 主流程 ----------------

def main():
    ap = argparse.ArgumentParser(description="自动定向越野地图生成器")
    ap.add_argument("--place", help="地点名，如 'Pacific Spirit Park, Vancouver'")
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--name", default=None, help="地图标题（默认用地点名）")
    ap.add_argument("--scale", type=int, default=None,
                    help="比例尺分母（与 --extent 同时给出时以比例尺为准）")
    # 图框旋转已于 v6.17 整体取消（出图恒北上）：--rotate 仅作
    # 兼容保留——外部脚本传入时一律按 0 处理并在日志注明，
    # 不报错、不生效。
    ap.add_argument("--rotate", type=float, default=0.0,
                    help=argparse.SUPPRESS)
    ap.add_argument("--declination", type=float, default=None,
                    help="磁偏角（度，东偏为正）：留空按图心经纬度 + "
                         "当天日期用 WMM2025 离线自动计算；给出数值 "
                         "则以该值为准（手动覆盖）")
    ap.add_argument("--north-color", default="#E30613",
                    help="磁北线颜色（默认 #E30613，用户定版红色）")
    ap.add_argument("--north-width", type=float, default=0.45,
                    help="磁北线线宽 pt（默认 0.45）")
    ap.add_argument("--north-spacing", type=float, default=None,
                    help="磁北线间距：短距离图为图面毫米、林地图为"
                         "地面米（ISOM 601 口径）；留空用现行值"
                         "（短距离 25mm / 林地 300m）")
    ap.add_argument("--controls", type=int, default=8, help="检查点数量，默认 8")
    ap.add_argument("--interval", type=float, default=5, help="等高距（米），默认 5")
    ap.add_argument("--seed", type=int, default=42, help="路线随机种子，换个数字换一条路线")
    ap.add_argument("--style", choices=["auto", "forest", "sprint"], default="auto",
                    help="图式：auto 按比例尺选（<=1:5000 短距离 ISSprOM，其余林地 ISOM）")
    ap.add_argument("--discipline",
                    choices=["sprint", "middle", "long", "relay"], default=None,
                    help="竞赛项目预设：影响检查点间距与路段取向（界面选项目时自动带上）")
    ap.add_argument("--extent-w", type=float, default=None,
                    help="图幅地面宽度（米）：界面拖框选范围时传入，覆盖比例尺推算的图幅")
    ap.add_argument("--extent-h", type=float, default=None,
                    help="图幅地面高度（米），与 --extent-w 配套")
    ap.add_argument("--points", default=None,
                    help="用户自选检查点：'lat,lon;lat,lon;...'，按顺序成线")
    ap.add_argument("--no-course", action="store_true",
                    help="底图模式：不设检查点、不画路线，只出地图本身")
    ap.add_argument("--out", default="output", help="输出目录")
    ap.add_argument("--start-pt", default=None,
                    help="自选模式指定起点位置 lat,lon（吸附到附近地物）")
    ap.add_argument("--finish-pt", default=None,
                    help="自选模式指定终点位置 lat,lon（吸附到附近地物）")
    ap.add_argument("--desc-json", default=None,
                    help="说明表修改 JSON（代码/特征/C栏/方位），行序与路线一致")
    ap.add_argument("--mode", choices=["normal", "score"], default="normal",
                    help="赛制：normal 普通顺序赛（默认）；score 积分赛"
                         "（无固定顺序，按检查点代码定分）")
    ap.add_argument("--time-limit", type=int, default=None,
                    help="积分赛限时（分钟），印在说明表表头与地图侧栏")
    args = ap.parse_args()

    if args.rotate:
        print("注意：图框旋转已取消（v6.17 起出图恒北上），"
              f"传入的转角 {args.rotate:+.0f}° 按 0 处理。")
        args.rotate = 0.0

    if args.place:
        lat, lon, disp = geocode(args.place)
        title = args.name or args.place.split(",")[0]
        print(f"地点：{disp}\n坐标：{lat:.5f}, {lon:.5f}")
    elif args.lat is not None and args.lon is not None:
        lat, lon = args.lat, args.lon
        title = args.name or f"{lat:.4f}, {lon:.4f}"
    else:
        raise SystemExit("请提供 --place 地名，或 --lat/--lon 经纬度。")

    # 磁偏角（v6.18）：WMM2025 按图心 + 当天日期离线自动计算，
    # --declination 给值则手动覆盖。投影带此角校正：地形内容绕
    # 图心旋转，磁北在图面上竖直（图面方位 = 真方位 − 磁偏角）。
    import declination as _decl_mod
    if args.declination is not None:
        decl = float(args.declination)
        decl_src = "手动指定"
    else:
        decl = _decl_mod.magnetic_declination(lat, lon)
        decl_src = "WMM2025 自动计算"
    print(f"磁偏角：{decl:+.1f}°（{decl_src}，图心 {lat:.5f},{lon:.5f}）")
    proj = Projector(lat, lon, decl_deg=decl)
    # 地图区纸面尺寸由「范围 × 比例尺」决定（v6.9 用户规则）：
    # 范围与比例尺同时给出时两者都为准 — 整片选定范围按选定
    # 比例尺出图，纸张幅面随之变大，不缩范围也不改比例尺；
    # 只给其一时按旧规矩互相推导（A4 幅面）。
    scale = args.scale
    if args.extent_w and args.extent_h:
        if not (150 <= args.extent_w <= 30000 and 100 <= args.extent_h <= 26000):
            raise SystemExit("出图范围不合理：宽度需在 150–30000 米之间。")
        half_w, half_h = args.extent_w / 2, args.extent_h / 2
        if not scale:
            scale = round(args.extent_w / (MAP_W_MM / 1000))
    elif scale:
        half_w = MAP_W_MM / 1000 * scale / 2
        half_h = MAP_H_MM / 1000 * scale / 2
    else:
        scale = 7500
        half_w = MAP_W_MM / 1000 * scale / 2
        half_h = MAP_H_MM / 1000 * scale / 2
    s_lat, w_lon, n_lat, e_lon = _frame_bbox(proj, half_w, half_h)
    print(f"图幅：{2*half_w:.0f} m x {2*half_h:.0f} m，比例尺 1:{scale}，"
          f"纸面 {2*half_w*1000/scale:.0f} x {2*half_h*1000/scale:.0f} mm")

    print("拉取 OpenStreetMap 地物…")
    elements = fetch_osm(s_lat, w_lon, n_lat, e_lon)
    print(f"  共 {len(elements)} 个要素")
    (areas, buildings, roads, waters_line, barriers, feature_pts,
     points, railways, powerlines, cliffs, bridges, peaks,
     oob, aerialways, org_meta) = organize(elements, proj,
                                                      half_w, half_h)
    # 禁区走廊（v6.24）：小径类虚线穿越禁区时，从禁区面里
    # 减掉两侧走廊（数据层处理，渲染与 .omap 共用此几何）
    import generalisation as _gen
    oob, oob_corridors = _gen.cut_oob_corridors(oob, roads,
                                                scale / 1000.0)
    if oob_corridors:
        print(f"  禁区走廊：{oob_corridors} 处小径穿越禁区，"
              f"已留 0.4 mm 白走廊")
    style = args.style
    if style == "auto":
        style = "sprint" if scale <= 5000 else "forest"
    print(f"  面状地物 {len(areas)}、建筑 {len(buildings)}、道路/小径 {len(roads)}、"
          f"点地物 {len(points)}、候选地物点 {len(feature_pts)}、图式 {style}")

    print("拉取高程并生成等高线…")
    _xs, _ys, _grid, elev_source = fetch_elevation_smart(proj, half_w, half_h)
    elev = (_xs, _ys, _grid)
    src_cn = "HRDEM（加拿大 LiDAR 1 米）" if elev_source == "hrdem" else "SRTM"
    print(f"  高程来源：{src_cn}，网格 {_grid.shape[1]}×{_grid.shape[0]}")
    landform_xy = []
    if style == "forest" and half_w >= 500:
        lf_elev = elev
        if _grid.shape[0] > 62 or _grid.shape[1] > 88:
            _sy = max(1, _grid.shape[0] // 31)
            _sx = max(1, _grid.shape[1] // 44)
            lf_elev = (_xs[::_sx], _ys[::_sy], _grid[::_sy, ::_sx])
        lf = landform_points(
            lf_elev, full_elev=elev,
            prom_min=1.0 if elev_source == "hrdem" else 3.0)
        landform_xy = lf
        if lf:
            _ok = [t for t in lf if t[3]["ok"]]
            feature_pts.extend((x, y, d) for x, y, d, _v in _ok)
            print(f"  高程识别地形特征 {len(lf)} 个（小丘/凹地，"
                  f"{src_cn} 推测；全周判读达标 {len(_ok)} 个作检查点"
                  f"候选，未达标的判山嘴/浅洼、只进核勘清单）")
    # 峰值标注改用高程实测：OSM 的 ele 标签常与地面实测不符（如 QE 公园
    # 标 152 米、LiDAR 实测约 127 米），以图幅高程网格 45 米内最高点为准
    if peaks:
        _fixed = []
        for (_px, _py, _ele, _nm) in peaks:
            _best = None
            for _dx in range(-45, 46, 15):
                for _dy in range(-45, 46, 15):
                    if _dx * _dx + _dy * _dy <= 45 * 45:
                        _v = _sample_elev(_xs, _ys, _grid,
                                          _px + _dx, _py + _dy)
                        _best = _v if _best is None else max(_best, _v)
            try:
                _osm_ele = float(_ele) if _ele else None
            except (TypeError, ValueError):
                _osm_ele = None
            if _best is not None and (_osm_ele is None
                                      or abs(_best - _osm_ele) >= 3):
                _fixed.append((_px, _py, f"{_best:.0f}", _nm))
            else:
                _fixed.append((_px, _py, _ele, _nm))
        peaks = _fixed

    # 短距离住宅地补面（v6.33）：OSM 住宅面覆盖不足时按建筑
    # 密度推定，须在冠层抓取之前——推定面一并进冠层掩膜。
    if style == "sprint":
        areas, org_meta["area_meta"], _res_faces = \
            _gen.infer_sprint_residential(areas, org_meta["area_meta"],
                                          buildings)
        if _res_faces:
            print(f"  综合：建筑密度推定住宅地 {len(_res_faces)} 片"
                  "（OSM 住宅面未覆盖处，短距离禁入画法）")

    # 冠层植被分级（HRDEM DSM−DTM）：只作背景层，OSM 植被面优先。
    # 块中心落在建筑面或城区用地（paved）内的块剔除，避免居民区
    # 被 DSM−DTM 的建筑高度差误判成林地。
    canopy, veg_note = [], None
    try:
        _mask_parts = list(buildings) + [p for k, p in areas
                                         if k in ("paved", "residential")]
        _mask = unary_union(_mask_parts) if _mask_parts else None
        canopy, veg_note = fetch_canopy(proj, half_w, half_h, _mask)
    except Exception as e:
        print(f"  冠层分级跳过（{e}）")
    if canopy:
        print(f"  植被分级来源：{veg_note}，冠层背景面 {len(canopy)} 个")
    elif veg_note:
        print(f"  植被分级：{veg_note}")

    # ===== 制图综合阶段（v6.19）：取舍与可信度在渲染前完成 =====
    # 架构：取数 → 综合/质检 → 渲染。综合阶段做三件事：林冠
    # 推断面按保守规则定级（覆盖率≠通行性，410 须佐证）、
    # 林地图式建成区画法（底色+主路、抑制逐栋）、为渲染后的
    # 核勘清单与地图质检准备带证据的植被记录。
    import generalisation as _gen
    canopy_records = _gen.grade_canopy_faces(
        canopy, areas, org_meta["area_meta"],
        [cs for _h, cs in roads]) if canopy else []
    # 碎面合并（v6.25）：同级间距 <0.4 mm 闭合、<0.55 mm²
    # 碎面并入邻面——哨兵实测的粘连问题在此处理，质检改为
    # 报告合并后状态（见 generalisation.merge_veg_fragments）
    veg_merge_stats = None
    if canopy_records:
        canopy_records, veg_merge_stats = \
            _gen.merge_veg_fragments(canopy_records,
                                     scale / 1000.0)
        if veg_merge_stats and \
                veg_merge_stats["after"] != veg_merge_stats["before"]:
            print(f"  综合：植被碎面合并 "
                  f"{veg_merge_stats['before']} → "
                  f"{veg_merge_stats['after']} 个面"
                  f"（并入碎面 {veg_merge_stats['absorbed']} 个）")
    # 植被边界「油入水」平滑 A/B 结论（v6.27，不启用）：
    # generalisation.smooth_faces_oil 在 McCartney 与
    # Cypress 两框实测均为近乎空转（边界总长 −0.2~0.7%、
    # 像素差 ≤0.1%、分级面积逐项不变）——本管线林冠边界
    # 源自高斯平滑场的等值线、顶点密集，拉普拉斯平滑无处
    # 发力；群内该法针对的是粗栅格转矢量的长段台阶， regime
    # 不同。函数保留备用，不进生产路径（见 v6.27 README）。
    # 公园草坪冠层降级（v6.28 追加，QE 三轮对测定版）：公园
    # 让位后冠层分级面透出，但 QE 公园的散树草坪被一个
    # 23.7 ha 的 406 巨面整片盖绿——其实测数据自证不是林
    # 地：面内覆盖率仅 48%、灌木层 13%、冠高 12 m，即「成
    # 熟散树 + 干净草坪」，ISOM 口径正是 402 开阔地散树
    # （黄 + 点屏），不是 406。判据（QE 七个 406 面逐一验
    # 证）：406 面落在公园类面内、与 OSM 林地/植被面的重
    # 叠 < 自身面积 25%（真林片如采石场 rim 重叠 67–100%、
    # 覆盖率 0.79+，不受影响）、且自身覆盖率 <60% → 撤销
    # 冠层面，地面回落公园处理。闭合雨林（Stanley）覆盖
    # 率 0.85+ 且多有 OSM wood 佐证，不动。
    if canopy_records:
        try:
            from shapely.ops import unary_union as _uu_dem
            _park_ps = [p for k, p in areas if k == "park"]
            _wood_ps = [p for k, p in areas
                        if k in ("forest", "veg_slow", "veg_walk",
                                 "veg_fight")]
            _park_u = _uu_dem(_park_ps) if _park_ps else None
            _wood_u = _uu_dem(_wood_ps) if _wood_ps else None
            if _park_u is not None:
                _kept_recs, _demoted = [], 0
                for _r in canopy_records:
                    _dem = False
                    if _r["kind"] == "veg_slow" \
                            and (_r.get("mean_frac") or 0) < 0.60:
                        _rp = _r["poly"].representative_point()
                        if _park_u.contains(_rp):
                            _ov = 0.0
                            if _wood_u is not None:
                                _ov = _r["poly"].intersection(
                                    _wood_u).area / _r["poly"].area
                            _dem = _ov < 0.25
                    if _dem:
                        _demoted += 1
                    else:
                        _kept_recs.append(_r)
                if _demoted:
                    canopy_records = _kept_recs
                    print(f"  综合：公园草坪冠层降级 {_demoted} 个面"
                          f"（406→402 散树草坪口径）")
        except Exception as _e:
            print(f"  综合：公园草坪冠层降级跳过（{_e}）")
    canopy_draw = [(r["kind"], r["poly"]) for r in canopy_records]
    if canopy_records:
        _n410 = sum(1 for r in canopy_records
                    if r["kind"] == "veg_fight")
        _ndn = sum(1 for r in canopy_records
                   if "降为 408" in r["evidence"])
        print(f"  综合定级：林冠面 {len(canopy_records)} 个，"
              f"410 定级 {_n410} 个，410 候选缺佐证降级 {_ndn} 个")
    osm_veg_records = _gen.osm_veg_records(areas,
                                           org_meta["area_meta"])
    derived_builtup = []
    if style == "forest":
        (areas, org_meta["area_meta"], buildings, feature_pts,
         derived_builtup, _supp) = _gen.forest_builtup(
            areas, org_meta["area_meta"], buildings, feature_pts)
        if _supp:
            print(f"  综合：林地建成区画法抑制逐栋建筑 {_supp} 栋"
                  f"（建成区底色+主路网，大地物保留）")
        if derived_builtup:
            print(f"  综合：建筑密度推定建成区 "
                  f"{len(derived_builtup)} 片（OSM 无 landuse 处）")

    # 道路六级分类（v6.20）：定级在综合阶段完成，渲染按级
    # 取线型，⑥级同时进核勘清单（与 weak 同集，不重复计数）。
    road_levels = _gen.classify_road_levels(org_meta["road_meta"])
    _lv_counts = {}
    for _lv in road_levels:
        _lv_counts[_lv] = _lv_counts.get(_lv, 0) + 1
    print("  综合：道路六级分类 "
          + "、".join(f"{_gen.ROAD_LEVEL_CN[k]} {_lv_counts.get(k, 0)} 段"
                      for k in sorted(_gen.ROAD_LEVEL_CN)))

    # 岩石/峭壁候选（v6.20）：HRDEM DTM 坡度+曲率提取，只进
    # 核勘清单、不绘制为符号；SRTM 回退区跳过并在清单注明。
    rock_cands, rock_note = [], None
    if elev_source == "hrdem":
        try:
            _fine = _sample_fine_dtm(proj, half_w, half_h)
            if _fine is not None:
                rock_cands = _gen.extract_rock_candidates(*_fine)
                print(f"  综合：岩石/峭壁候选 {len(rock_cands)} 处"
                      "（DTM 推断，只进核勘清单、不绘制）")
            else:
                rock_note = ("HRDEM DTM 细网格采样失败，岩石/峭壁"
                             "候选提取跳过")
        except Exception as e:
            rock_note = f"岩石/峭壁候选提取失败跳过（{e}）"
            print(f"  综合：{rock_note}")
    else:
        rock_note = ("本图高程为 SRTM 回退（无 HRDEM DTM），岩石/"
                     "峭壁候选提取跳过——候选提取需要 LiDAR "
                     "地面模型")

    # 公园让位（v6.28，四地对照）：leisure=park 是「公园范围」
    # 不是地面覆盖——其内的冠层分级面、OSM 林地/植被、硬地、
    # 开阔地、水体以各自图式为准，公园黄只填剩余空地。旧画法
    # 把整个公园面涂成开阔地黄 + 散树点屏压在所有图层之上：
    # Stanley Park 的雨林整片变草坪、QE 园内林地斑块消失、
    # Trout Lake 点屏打进湖面，三图同源。沼泽同理让位于水体
    # （Trout Lake 东岸沼泽纹压进湖里）。
    try:
        from shapely.ops import unary_union as _uu_prec
        _cover_parts = [p for _k, p in canopy_draw]
        _cover_kinds = ("forest", "veg_slow", "veg_walk",
                        "veg_fight", "paved", "residential", "orchard", "open",
                        "sand", "bare_rock", "scree", "marsh",
                        "water")
        _cover_parts += [p for _k, p in areas
                         if _k in _cover_kinds]
        _cover_u = _uu_prec(_cover_parts) if _cover_parts else None
        _water_u2 = _water_union_sanitised(
            areas, 4 * half_w * half_h)
        if _cover_u is not None or _water_u2 is not None:
            _new_areas, _new_meta = [], []
            for (_k, _p), _m in zip(areas, org_meta["area_meta"]):
                if _k == "park" and _cover_u is not None:
                    _p = _p.difference(_cover_u)
                elif _k == "marsh" and _water_u2 is not None:
                    _p = _p.difference(_water_u2)
                if _p is not None and not _p.is_empty:
                    _new_areas.append((_k, _p))
                    _new_meta.append(_m)
            areas, org_meta["area_meta"] = _new_areas, _new_meta
    except Exception as _e:
        print(f"  综合：公园让位处理跳过（{_e}）")

    # 独立树选画（v6.28 追加，用户指认「绿圈别扭」）：ISOM
    # 417 是「突出大树」的选画符号——只给开阔地上显著的独
    # 立树。此前 OSM natural=tree 逐棵直译（Trout Lake
    # 724 棵全画、成排行道树与林内树一棵不落）。选画规则：
    # ① 落在冠层分级面 / OSM 林地植被 / 水面 / 硬地（含居
    # 民区底色）内的不画——那些地面自有表达；② 只保留开
    # 阔地类（公园/开阔地/果园/沙地）内的，以及林地图式下
    # 无面归属的空地上的；③ 幸存者再按 14 m 最小间距贪心
    # 保留（成簇者交给 402 点屏表达，不再逐棵画圈）。
    if points and any(k == "tree" for _x, _y, k in points):
        try:
            from shapely.ops import unary_union as _uu_tree
            from shapely.geometry import Point as _Pt
            _block_ps = [p for _k, p in canopy_draw]
            _block_ps += [p for _k, p in areas
                          if _k in ("forest", "veg_slow", "veg_walk",
                                    "veg_fight", "water", "paved",
                                    "residential")]
            _open_ps = [p for _k, p in areas
                        if _k in ("park", "open", "orchard", "sand",
                                  "bare_rock", "scree")]
            _all_ps = [p for _k, p in areas]
            _block_u = _uu_tree(_block_ps) if _block_ps else None
            _open_u = _uu_tree(_open_ps) if _open_ps else None
            _all_u = _uu_tree(_all_ps) if _all_ps else None
            _cand = []
            for _x, _y, _k in points:
                if _k != "tree":
                    continue
                _pt = _Pt(_x, _y)
                if _block_u is not None and _block_u.contains(_pt):
                    continue
                if _open_u is not None and _open_u.contains(_pt):
                    _cand.append((_x, _y))
                elif style == "forest" and not (
                        _all_u is not None and _all_u.contains(_pt)):
                    _cand.append((_x, _y))
            _kept_xy, _cells = [], {}
            for _x, _y in _cand:
                _cell = (int(_x // 14), int(_y // 14))
                _hit = False
                for _di in (-1, 0, 1):
                    for _dj in (-1, 0, 1):
                        for _qx, _qy in _cells.get(
                                (_cell[0] + _di, _cell[1] + _dj), ()):
                            if (_x - _qx) ** 2 + (_y - _qy) ** 2 < 196:
                                _hit = True
                                break
                        if _hit:
                            break
                    if _hit:
                        break
                if not _hit:
                    _kept_xy.append((_x, _y))
                    _cells.setdefault(_cell, []).append((_x, _y))
            _kept_set = set(_kept_xy)
            _n_tree0 = sum(1 for _x, _y, _k in points if _k == "tree")
            points = [(_x, _y, _k) for _x, _y, _k in points
                      if _k != "tree" or (_x, _y) in _kept_set]
            print(f"  综合：独立树选画 {_n_tree0} → {len(_kept_xy)} 棵"
                  f"（417 只画开阔地显著独立树）")
        except Exception as _e:
            print(f"  综合：独立树选画跳过（{_e}）")

    # 等高线综合（v6.20）：保形平滑/抽稀（偏离上限钉死）、
    # 碎线抑制、陡坡区穿道路断开让位。失败回退旧绘制路径。
    contour_pack = None
    try:
        # v6.28：掩膜并集先净化（假海面曾让海岸图幅等高线全灭）
        _wu = _water_union_sanitised(areas, 4 * half_w * half_h)
        _break_lines = []
        for _hw, _cs in roads:
            _st = ROAD_STYLE.get(_hw)
            _fillw = _st[1] if _st else 0.5
            _half = max(0.4, _fillw * 0.3528 * scale / 1000.0 / 2.0)
            _break_lines.append((_cs, _half))
        contour_pack = _gen.generalise_contours(
            elev, args.interval, scale, _break_lines, _wu)
        _cst = contour_pack["stats"]
        print(f"  综合：等高线 {_cst['lines_before']} 条 → "
              f"{_cst['lines_after']} 条，总长 "
              f"{_cst['length_before_m']} → "
              f"{_cst['length_after_m']} m；剔除小圈 "
              f"{_cst['dropped_loops']}、碎线 "
              f"{_cst['dropped_frags']}；陡坡避让断开 "
              f"{_cst['breaks']} 处；偏离均值 "
              f"{_cst['dev_mean_m']} m / p95 {_cst['dev_p95_m']} m "
              f"/ 最大 {_cst['dev_max_m']} m（上限 "
              f"{_cst['dev_cap_mm']} mm 纸面），基线保留 "
              f"{_cst['retained_share']}")
        if _cst.get("form_lines"):
            print(f"  综合：辅助等高线 {_cst['form_lines']} 段、"
                  f"总长 {_cst['form_length_m']} m（半距虚线，"
                  f"间距阈值 {_cst.get('form_spacing_mm')} mm）")
    except Exception as e:
        contour_pack = None
        print(f"  综合：等高线综合失败、回退原始绘制（{e}）")

    print("生成路线…")
    mode_label = ""
    if args.no_course:
        course = None
        mode_label = "无路线底图"
        print("  底图模式：不设检查点")
    elif args.points:
        user_xy = []
        for pair in args.points.split(";"):
            pair = pair.strip()
            if not pair:
                continue
            la, lo = pair.split(",")
            user_xy.append(proj(float(la), float(lo)))
        if not 1 <= len(user_xy) <= 20:
            raise SystemExit("自选检查点数量需在 1–20 个之间"
                             "（0 个请用底图模式）。")
        s_xy = f_xy = None
        if args.start_pt:
            _la, _lo = args.start_pt.split(",")
            s_xy = proj(float(_la), float(_lo))
        if args.finish_pt:
            _la, _lo = args.finish_pt.split(",")
            f_xy = proj(float(_la), float(_lo))
        course = gen_course_custom(feature_pts, user_xy, half_w, half_h,
                                   start_xy=s_xy, finish_xy=f_xy)
        mode_label = "自选路线"
        print(f"  用户自选 {len(user_xy)} 个检查点（按点选顺序）")
    elif args.discipline:
        d = DISCIPLINES[args.discipline]
        course = gen_course(feature_pts, args.controls, args.seed, half_w, half_h,
                            spacing=d["spacing"], far=d["far"])
        mode_label = d["label"]
        print(f"  项目预设：{mode_label}（点距 ≥{d['spacing']} m 取向）")
    else:
        course = gen_course(feature_pts, args.controls, args.seed, half_w, half_h)
    start, controls, finish = course if course else (None, [], None)
    if course:
        total = sum(math.dist(a[:2], b[:2])
                    for a, b in zip([start] + controls + [finish],
                                    ([start] + controls + [finish])[1:]))
        climb = course_climb(elev, [start] + controls + [finish])
    else:
        total, climb = 0.0, 0.0
    codes = [101 + i for i in range(len(controls))]
    if course:
        print(f"  起点 + {len(controls)} 个检查点 + 终点，"
              f"直线总长约 {total:.0f} m，参考爬升约 {climb:.0f} m")
    score_mode = (args.mode == "score")
    score_total = 0   # 说明表修改（desc-json）应用后、codes 定稿再算

    # C 栏标记：同类点地物在 90 米内还有另一个时，标出本点在群中的方位
    POINTY = ("独立树", "巨石", "泉", "野餐桌", "饮水点", "长凳", "喷泉", "水塔")
    c_marks = []
    for c in controls:
        mark = None
        if c[2] in POINTY:
            nb = [p for p in feature_pts if p[2] == c[2] and p is not c
                  and math.dist(p[:2], c[:2]) <= 90]
            if nb:
                mx = sum(p[0] for p in nb) / len(nb)
                my = sum(p[1] for p in nb) / len(nb)
                dx = 0 if abs(c[0] - mx) < 15 else (1 if c[0] > mx else -1)
                dy = 0 if abs(c[1] - my) < 15 else (1 if c[1] > my else -1)
                mark = (dx + 1, 1 - dy)
        c_marks.append(mark)

    # 说明表修改（网页端可编辑表格回传）：代码/特征/C栏/方位
    side_marks = [None] * (len(controls) + 2)
    desc_rows = None   # v6.16：应用成功的 desc-json 行，供下方 trows 透传符号字段
    if args.desc_json and course:
        try:
            orows = json.loads(Path(args.desc_json).read_text(
                encoding="utf-8")).get("rows", [])
            if len(orows) == len(controls) + 2:
                desc_rows = orows
                def _apply_desc(pt, row):
                    d = str(row.get("desc") or "").strip()
                    return (pt[0], pt[1], d) if d else pt
                start = _apply_desc(start, orows[0])
                finish = _apply_desc(finish, orows[-1])
                new_controls = []
                for i, c in enumerate(controls):
                    row = orows[i + 1]
                    new_controls.append(_apply_desc(c, row))
                    if row.get("code"):
                        try:
                            codes[i] = int(row["code"])
                        except (TypeError, ValueError):
                            pass
                    cv = row.get("c")
                    if cv == "none":
                        c_marks[i] = None
                    elif isinstance(cv, str) and "," in cv:
                        try:
                            _a, _b = cv.split(",")
                            c_marks[i] = (int(_a), int(_b))
                        except ValueError:
                            pass
                controls = new_controls
                course = (start, controls, finish)
                for i, row in enumerate(orows):
                    if row.get("side") in SIDE_POS:
                        side_marks[i] = row["side"]
                print(f"  已应用说明表修改（{len(orows)} 行）")
            else:
                print("  说明表行数与路线点数不一致，已忽略修改")
        except Exception as e:
            print(f"  说明表修改读取失败，已忽略：{e}")

    if score_mode and course:
        import course_audit as _ca_mod
        score_total = sum(_ca_mod.score_points(c) for c in codes)
        print(f"  积分赛模式：{len(controls)} 个检查点，总分值 "
              f"{score_total} 分"
              + (f"，限时 {args.time_limit} 分钟" if args.time_limit
                 else ""))

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = "".join(ch if ch.isalnum() else "-" for ch in title).strip("-").lower() or "map"
    base = out_dir / f"orienteering-{slug}-s{args.seed}"
    subtitle = (f"Orienteering map (auto-generated)  |  Scale 1:{scale}  |  "
                f"Contours {args.interval:g} m  |  {time.strftime('%Y-%m-%d')}"
                + (f"  |  {mode_label}" if mode_label else ""))
    draw_map(str(base), title + " — Orienteering", subtitle, proj, half_w, half_h,
             scale, areas, buildings, roads, waters_line, barriers,
             elev, args.interval, course, codes, total, climb, points, style,
             c_marks=c_marks, side_marks=side_marks,
             railways=railways, powerlines=powerlines, cliffs=cliffs,
            bridges=bridges, peaks=peaks, elev_source=elev_source,
             canopy=canopy_draw, oob=oob,
             aerialways=aerialways, mode=args.mode,
             score_total=score_total, time_limit=args.time_limit,
             decl_deg=decl, north_color=args.north_color,
             north_lw=args.north_width,
             north_spacing=args.north_spacing,
             contour_pack=contour_pack, road_levels=road_levels,
             labels=org_meta.get("labels", ()))

    # 核勘清单 + 地图级质检（v6.19，与综合阶段配套）：只记录、
    # 只报告，不改变图面、不拦截出图。底图与带路线任务都产出。
    try:
        _date = time.strftime("%Y-%m-%d")
        # 核勘清单的路径项 = 六级⑥（与 organise 的 weak 标记
        # 同集同口径，v6.19 的 105 条即此集合，不重复计数）
        _weak_roads = [(m, cs) for (_h, cs), m, _lv
                       in zip(roads, org_meta["road_meta"],
                              road_levels)
                       if _lv == 6]
        # 疑似禁区候选只在野外场景启用（林冠覆盖 ≥20%）：
        # 农田区满图农田时逐块提示没有意义（v6.25）
        _canopy_share = (sum(r["area"] for r in canopy_records)
                         / float(4 * half_w * half_h)) \
            if canopy_records else 0.0
        _suspects = org_meta.get("suspect_areas") or ()
        if _canopy_share < 0.2:
            # 未标注大地块的提示仍受野外场景门限约束；
            # access=private 候选（v6.28）数量少而具体，
            # 城区图幅同样保留。
            _suspects = [s for s in _suspects if s[1] == "private"]
        _s_items, _s_agg = _gen.build_survey_items(
            canopy_records, _weak_roads, landform_xy,
            derived_builtup, proj, rock_candidates=rock_cands,
            suspect_areas=_suspects)
        _sp, _sj = _gen.write_survey(
            f"{base}-survey", _s_items, _s_agg,
            {"title": title, "lat": lat, "lon": lon,
             "scale": scale, "date": _date,
             "notes": [rock_note] if rock_note else []})
        print(f"  核勘清单：{len(_s_items)} 项低可信地物"
              f"（{_sp} / {_sj}）")
        # 实勘明细表格（v6.24，用户定：出图必出明细）：疑问
        # 逐项 + 设点决定区。候选 = 全周判读通过的地形点优
        # 先 + OSM 地物点（10 m 网格去重、图幅内，表列前 40）
        _cands = []
        for _pt in landform_xy:
            if len(_pt) > 3 and _pt[3] and _pt[3].get("ok"):
                _la, _lo = proj.inverse(_pt[0], _pt[1])
                _cands.append((_la, _lo, _pt[2],
                               "DEM 全周判读通过"))
        _seen10 = set()
        for _x, _y, _desc in feature_pts:
            _key = (round(_x / 10), round(_y / 10))
            if _key in _seen10:
                continue
            if abs(_x) > half_w * 0.97 or abs(_y) > half_h * 0.96:
                continue
            _seen10.add(_key)
            _la, _lo = proj.inverse(_x, _y)
            _cands.append((_la, _lo, _desc, "OSM 地物点"))
        _cands_total = len(_cands)
        _course_rows = []
        if course:
            _la, _lo = proj.inverse(start[0], start[1])
            _course_rows.append(("起点 ▲", _la, _lo, start[2]))
            for _i, _c in enumerate(controls):
                _la, _lo = proj.inverse(_c[0], _c[1])
                _course_rows.append(
                    (f"检查点 {101 + _i}", _la, _lo, _c[2]))
            _la, _lo = proj.inverse(finish[0], finish[1])
            _course_rows.append(("终点 ◎", _la, _lo, finish[2]))
        _stp = _gen.write_survey_table(
            f"{base}-survey-table", _s_items, _s_agg,
            {"title": title, "lat": lat, "lon": lon,
             "scale": scale, "date": _date},
            candidates=_cands[:40], course_rows=_course_rows,
            cand_total=_cands_total)
        print(f"  实勘明细表：{_stp}（疑问 {len(_s_items)} 项"
              f"、设点候选 {_cands_total} 个）")
        import map_qc as _mqc
        _qctx = {
            "title": title, "lat": lat, "lon": lon, "scale": scale,
            "interval": args.interval, "style": style,
            "decl_deg": decl, "decl_src": decl_src,
            "elev_source": elev_source,
            "north_color": args.north_color,
            "half_w": half_w, "half_h": half_h, "date": _date,
            "has_course": bool(course),
            "areas": areas, "canopy_records": canopy_records,
            "roads": roads, "waters_line": waters_line,
            "barriers": barriers, "railways": railways,
            "powerlines": powerlines, "aerialways": aerialways,
            "cliffs": cliffs, "buildings_n": len(buildings),
            "building_fills": classify_building_fills(buildings),
            "points": points, "peaks_n": len(peaks),
            "oob_n": len(oob), "oob_corridors": oob_corridors,
            "veg_merge": veg_merge_stats,
            "elev": elev,
            "weak_paths_n": len(_weak_roads),
            "road_levels": road_levels,
            "contour_stats": contour_pack["stats"]
            if contour_pack else None,
            "contour_display_elev": contour_pack["display_elev"]
            if contour_pack else None,
            "contour_lines": contour_pack["lines"]
            if contour_pack else [],
            "rock_candidates_n": len(rock_cands),
        }
        _qp, _qj = _mqc.write_map_qc(f"{base}-mapqc", _qctx)
        _qdata = json.loads(Path(_qj).read_text(encoding="utf-8"))
        if _qdata["warnings"]:
            print(f"  地图质检：{len(_qdata['warnings'])} 项告警"
                  f"（{_qp}）")
            for _w in _qdata["warnings"]:
                print(f"    [QC] {_w}")
        else:
            print(f"  地图质检：无告警（{_qp}）")
    except Exception as e:
        print(f"  核勘清单/地图质检生成失败（不影响地图）：{e}")

    # OOM 工程导出（v6.21）：地形内容 → .omap 单向桥（OOM 里
    # 是可编辑矢量对象 + UTM 地理配准，磁偏角写入配准），与
    # 路线无关——底图与带路线任务都产出；失败不影响地图本体。
    try:
        import omap_export as _ox
        _octx = {
            "title": title, "proj": proj, "lat": lat, "lon": lon,
            "scale": scale, "style": style,
            "interval": args.interval, "decl_deg": decl,
            "half_w": half_w, "half_h": half_h,
            "areas": areas, "canopy": canopy_draw, "oob": oob,
            "sea_fill": _sea_fill_map(areas, 4 * half_w * half_h),
            "buildings": buildings, "roads": roads,
            "road_levels": road_levels,
            "waters_line": waters_line, "barriers": barriers,
            "railways": railways, "powerlines": powerlines,
            "aerialways": aerialways, "cliffs": cliffs,
            "bridges": bridges, "points": points, "peaks": peaks,
            "contour_pack": contour_pack, "elev": elev,
        }
        _opath, _ostats = _ox.export_omap(f"{base}.omap", _octx)
        print(f"  OOM 工程：{_opath}（对象 "
              f"{_ostats['_total_objects']} 个，符号集 "
              f"{_ostats['_symbol_set']}）")
        for _fb in _ostats["_fallbacks"]:
            print(f"    [OMAP] {_fb}")
    except Exception as e:
        print(f"  OOM 工程导出失败（不影响地图）：{e}")

    # 检查点说明与说明表数据
    if not course:
        lines = [f"{title} 定向地图（无路线底图，种子 {args.seed}，"
                 f"比例尺 1:{scale}，等高距 {args.interval:g} 米）",
                 "本图未设检查点，为无路线底图。",
                 "在网页端自己点选检查点后重新生成，"
                 "即可得到带路线和检查点说明表的地图。"]
        (out_dir / f"orienteering-{slug}-s{args.seed}-controls.txt"
         ).write_text("\n".join(lines), encoding="utf-8")
        (out_dir / f"orienteering-{slug}-s{args.seed}-table.json"
         ).write_text(json.dumps({"rows": []}, ensure_ascii=False),
                      encoding="utf-8")
    else:
        # 检查点说明
        if score_mode:
            lines = [f"{title} 定向积分赛（Score，"
                     f"{mode_label + '，' if mode_label else ''}"
                     f"种子 {args.seed}，比例尺 1:{scale}，"
                     f"等高距 {args.interval:g} 米）",
                     f"共 {len(controls)} 个检查点，总分值 "
                     f"{score_total} 分"
                     + (f"，限时 {args.time_limit} 分钟"
                        if args.time_limit else "")
                     + "。无固定顺序，在限时内自由规划路线取点。",
                     f"起点：{start[2]}"
                     f"{'（' + SIDE_LABEL[side_marks[0]] + '）' if side_marks[0] else ''}"
                     "（三角）"]
            for i, c in enumerate(controls, 1):
                _sn = f"（{SIDE_LABEL[side_marks[i]]}）" if side_marks[i] else ""
                _pts = _ca_mod.score_points(codes[i - 1])
                lines.append(f"  [代码 {codes[i - 1]}] {c[2]}{_sn}"
                             f"（{_pts} 分）")
            _fs = f"（{SIDE_LABEL[side_marks[-1]]}）" if side_marks[-1] else ""
            lines.append(f"终点：{finish[2]}{_fs}（双圆）")
            lines.append(f"总分值：{score_total} 分。")
        else:
            lines = [f"{title} 定向路线（{mode_label + '，' if mode_label else ''}"
                     f"种子 {args.seed}，比例尺 1:{scale}，"
                     f"等高距 {args.interval:g} 米）",
                     f"全长约 {total:.0f} 米，参考爬升约 {climb:.0f} 米（{src_cn} 估计）。",
                     f"起点：{start[2]}"
                     f"{'（' + SIDE_LABEL[side_marks[0]] + '）' if side_marks[0] else ''}"
                     "（三角）"]
            prev = start
            for i, c in enumerate(controls, 1):
                d = math.dist(prev[:2], c[:2])
                _sn = f"（{SIDE_LABEL[side_marks[i]]}）" if side_marks[i] else ""
                lines.append(f"  {i}. [代码 {codes[i - 1]}] {c[2]}{_sn}"
                             f"（距上一点约 {d:.0f} m）")
                prev = c
            _fs = f"（{SIDE_LABEL[side_marks[-1]]}）" if side_marks[-1] else ""
            lines.append(f"终点：{finish[2]}{_fs}（双圆，距上一点约 "
                         f"{math.dist(prev[:2], finish[:2]):.0f} m）")
        lines.append("特征说明由地物类型自动生成，仅供参考。")
        if any(c[2] in ("小丘", "凹地") for c in controls):
            lines.append(f"注：小丘/凹地为 {src_cn} 高程推测的地形特征，实地使用前请核对。")
        (out_dir / f"orienteering-{slug}-s{args.seed}-controls.txt").write_text(
            "\n".join(lines), encoding="utf-8")
        trows = []
        seq = [start] + controls + [finish]
        for idx, pt in enumerate(seq):
            if idx == 0:
                n, code, leg, cm = "S", None, None, None
            elif idx == len(seq) - 1:
                n, code, cm = "F", None, None
                leg = round(math.dist(seq[idx - 1][:2], pt[:2]))
            else:
                n, code = idx, codes[idx - 1]
                leg = round(math.dist(seq[idx - 1][:2], pt[:2]))
                m = c_marks[idx - 1]
                cm = f"{m[0]},{m[1]}" if m else "none"
            _row = {"n": n, "code": code, "desc": pt[2], "leg": leg,
                    "c": cm, "side": side_marks[idx] or "auto"}
            if score_mode and code is not None:
                _row["points"] = _ca_mod.score_points(code)
            # v6.16：网页符号选择器的显式符号与 E/F/G/H 文字字段
            # 原样透传进 -table.json（desc_sheet 据此渲染、网页端
            # 据此回显选择器状态）；空值不写，保持旧文件形态。
            if desc_rows is not None and idx < len(desc_rows):
                for _k in ("c_sym", "d_sym", "e_sym", "g_sym", "h_sym",
                           "e", "f", "g", "h"):
                    _v = desc_rows[idx].get(_k)
                    if isinstance(_v, str) and _v.strip():
                        _row[_k] = _v.strip()
            trows.append(_row)
        (out_dir / f"orienteering-{slug}-s{args.seed}-table.json").write_text(
            json.dumps({"rows": trows, "mode": args.mode,
                        "timeLimit": args.time_limit},
                       ensure_ascii=False), encoding="utf-8")
        # 图形版说明表（独立附件，地图本体不印说明表）
        try:
            import desc_sheet
            dpng, dpdf = desc_sheet.render_sheet(
                trows, f"{base}-descriptions", title=title, scale=scale,
                interval=args.interval, total=total, climb=climb,
                mode_label=mode_label, mode=args.mode,
                time_limit=args.time_limit)
            print(f"  图形说明表：{dpng} / {dpdf}")
        except Exception as e:
            print(f"  图形说明表生成失败（不影响地图）：{e}")
        # IOF XML v3 赛道导出（独立附件，可导入 Purple Pen 等软件）
        try:
            import course_xml
            xpath = course_xml.export_course_xml(
                f"{base}-course.xml", seq, codes, proj, half_w, half_h,
                scale, title, total, climb)
            print(f"  IOF XML 赛道：{xpath}")
        except Exception as e:
            print(f"  IOF XML 导出失败（不影响地图）：{e}")
        # 路线一致性检查（仅提示，不影响出图；规则源自 Purple Pen
        # Event Audit 精简版）。自选模式下未被用户指定的起/终点不算
        # 「指定」——自动补位的不放进检查序列，NO_START/NO_FINISH
        # 据此判定；预设/自动路线起终点由程序成套生成，视为已指定。
        try:
            import course_audit
            custom = bool(args.points)
            start_ok = (not custom) or args.start_pt is not None
            finish_ok = (not custom) or args.finish_pt is not None
            if finish[:2] == start[:2]:
                finish_ok = False   # 终点退化为与起点同位 = 无终点
            apts = []
            if start_ok:
                apts.append({"role": "start", "num": None, "code": None,
                             "x": start[0], "y": start[1],
                             "desc": start[2]})
            for i, c in enumerate(controls):
                apts.append({"role": "control", "num": i + 1,
                             "code": codes[i], "x": c[0], "y": c[1],
                             "desc": c[2]})
            if finish_ok:
                apts.append({"role": "finish", "num": None, "code": None,
                             "x": finish[0], "y": finish[1],
                             "desc": finish[2]})
            awarn = course_audit.audit_course(apts, total, climb,
                                              half_w, half_h,
                                              mode=args.mode)
            areport = course_audit.format_report(
                title, f"{lat:.5f}, {lon:.5f}", scale, len(controls),
                total, climb, awarn, mode=args.mode,
                score_total=score_total)
            apath = f"{base}-audit.txt"
            Path(apath).write_text(areport, encoding="utf-8")
            Path(f"{base}-audit.json").write_text(
                json.dumps({"warnings": awarn}, ensure_ascii=False),
                encoding="utf-8")
            if awarn:
                print(f"  一致性检查：发现 {len(awarn)} 项提示"
                      f"（详见 {apath}）")
                for w in awarn:
                    print(f"    [{w['severity']}] {w['message']}")
            else:
                print("  一致性检查：未发现问题")
        except Exception as e:
            print(f"  一致性检查失败（不影响地图）：{e}")
    print(f"完成：{base}.png / .pdf / -controls.txt")


if __name__ == "__main__":
    main()
