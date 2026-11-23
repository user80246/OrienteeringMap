#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自动定向越野地图生成器 v6.35
==========================
输入一个地点（地名或经纬度），自动：
  1. 从 OpenStreetMap（Overpass API）拉取公开地理数据：道路、小径、建筑、水系、植被/土地覆盖；
  2. 拉取高程生成等高线：加拿大范围内优先用 NRCan HRDEM（机载 LiDAR 衍生的
     1 米地面模型，经 STAC/COG 读取）；其余地区默认用 Copernicus DEM
     GLO-30（30 米，AWS 公开桶 COG 窗口读取，v6.35 起）；两者都失败时
     才回退 OpenTopoData（SRTM）；
  3. 按定向越野地图（ISOM/ISSprOM 简化风格）渲染成可打印的 A4 地图；
  4. 自动生成一条比赛路线：起点（三角）、检查点（圆圈+序号）、终点（双圆），
     检查点优先落在小径交汇点、建筑角、水边等真实地物上；
  5. 输出 PNG + PDF，并附一份文字版检查点说明（controls.txt）。

数据来源与许可：
  - 地物 © OpenStreetMap contributors（ODbL）
  - 高程：加拿大 HRDEM（NRCan）；其余 Copernicus DEM GLO-30
    （© ESA/Airbus，Copernicus Programme）；兜底 SRTM via OpenTopoData
注意：本工具生成的地图为训练/练习用途，未经实地勘测与制图审核，
      不是正式比赛认证地图；野外使用请遵守当地公园与土地管理规定。

用法示例：
  python orienteering_map.py --place "Pacific Spirit Park, Vancouver"
  python orienteering_map.py --lat 49.2537 --lon -123.2152 --scale 7500 --controls 8
"""

import argparse
import json
import math
import os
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

import governance as _gov   # 结构治理（v6.56）：交接校验/变更记录/状态登记/阶段追溯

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

# 标准纸（mm，短边×长边，面积升序）——图纸随图幅推导后（v6.9
# 规则）报告最小可容纳的标准纸，供打印选纸；报告不改图纸
# 尺寸、不改比例尺（比例尺只许用户显式改，2026-11-11 裁定）。
_PAPER_SIZES = [("A5", 148, 210), ("A4", 210, 297),
                ("A3", 297, 420), ("A2", 420, 594),
                ("A1", 594, 841), ("A0", 841, 1189)]


def _r112_watch(areas, tag):
    """r112 定点诊断（env ORIMAP_R112_DIAG=1 才动）：
    D-V11 四块＋D-V1 两块质心处 areas 覆盖 kind 栈，
    供逐阶段定位退地/挡转工序。"""
    if os.environ.get("ORIMAP_R112_DIAG", "0") == "0":
        return
    try:
        from shapely.geometry import Point as _WPt
        for _nm, (_wx, _wy) in {
                "b198": (-297.4, 123.2), "b203": (-330.0, 116.8),
                "b250": (134.3, -200.4), "b200": (-110.0, 122.1),
                "b302": (91.2, -16.6), "b316": (86.7, -71.1)}.items():
            _pt = _WPt(_wx, _wy)
            _stk = [f"{_k}:{_p.area:.0f}" for _k, _p in areas
                    if _p is not None and not _p.is_empty
                    and _p.contains(_pt)]
            print(f"  [r112watch {tag}] {_nm} "
                  f"({'/'.join(_stk) if _stk else '空'})")
    except Exception as _we:
        print(f"  [r112watch {tag}] 失败 {_we}")


def _paper_fit(w_mm, h_mm):
    """图纸尺寸 → (标准纸名, 向)；超出 A0 返回自定义。"""
    for name, pw, ph in _PAPER_SIZES:
        if w_mm <= pw and h_mm <= ph:
            return name, "竖"
        if w_mm <= ph and h_mm <= pw:
            return name, "横"
    return "自定义尺寸", ""


def _sheet_size_mm(half_w, half_h, scale, body_only=False):
    """图纸尺寸推导（与 render 同式）：地图幅面 = 范围×比例
    尺；独立版加紧凑边距（左 8 / 右 6 / 底 10 / 顶 5＋信息
    带 17 mm），图体模式恰等于地图幅面。"""
    map_w = 2 * half_w * 1000.0 / scale
    map_h = 2 * half_h * 1000.0 / scale
    if body_only:
        return map_w, map_h
    return 8 + map_w + 6, 10 + map_h + 17 + 5

# ---------------- 配色（定向风格，简化版 ISOM/ISSprOM） ----------------
C_FOREST   = "#D9ECCB"   # 林地（浅绿）
C_SCRUB    = "#B5D99C"   # 灌木（中绿）
C_OPEN     = "#F7E8A0"   # 开阔地/草地（黄）
C_PARK     = "#E4EFC0"   # 公园草坪（黄绿）
C_SAND     = "#EAD27E"   # 沙地（v6.39：旧 #F9EFC4 近米白，与 401 黄/白地
                         # 分不开（Jericho 对照）；改黄褐成带，与 open 黄可区分）
C_WATER    = "#009EE0"   # 水体（蓝，ISOM 标准蓝）
C_BUILDING = "#333333"   # 建筑（近黑）
C_CONTOUR  = "#AC743A"   # 等高线（棕；r106 换成图实测 (172,116,58)）
C_COURSE   = "#B400B4"   # 路线（品红紫，定向标准色）
C_TREE     = "#01B123"   # 独立树符号（绿；v6.40 取 QE 成图主绿，色标表注记）

# 风格调色板：林地 ISOM（白=可跑林地，黄=开阔地，绿=植被按可跑性）
#             短距离 ISSprOM（建筑深灰，铺装面浅棕，草坪黄绿）
# 水体蓝（v6.17 改）：旧值 #009EE0 偏深、偏饱和，UBC 对照图上
# 海面压得过重。对照 GVOC 成品图采样：UBC 成品图水体主色
# (0,252,252)、Mount Seymour (12,180,255)、Silver Valley
# (35,207,253)、QE 公园 (11,249,255)——同属明亮的青蓝家族；
# 大面海水取该家族的平静浅蓝定值 #66CCF5。点状水符号
# （泉/喷泉/饮水点）仍用 C_WATER 的 ISOM 标准蓝，不随面色。
# v6.40 整表换色（Lijian 定规「颜色完全参照成图色标」，
# reference/palette-from-finished-maps-2026-11-17.md 按标号
# 对位）：水面 301 → 纯青 #00FFFF；401 黄 → #FFBB36；
# 406/408/410 绿三档 → #C2FFBA/#8AFF73/#3DFF17（荧光系，
# 替换原 ISOM 百分比薄荷系）；407/409 纹理线色随 410；
# 501 铺装 → #F2C9AA；502 路填 → #E8A774；520 分两路——
# 花坛/临时禁入紫品红 #A659C0、住宅园地橄榄 #9EBA00；
# 521 建筑 → 中灰 #7F7F7F（两样式；林地图 ISOM 本为黑，
# 本轮从成图色标）。
# r106 转正（Lijian 2026-11-21 裁定，采用 r105 V5 实验
# 结论）：整表换成图描摹实测色（trace v2 采样）——401
# (250,184,52)、406 (205,250,190)、408 (96,205,64)、410
# (18,170,34)、water (4,250,252)、paved (233,168,119)、
# olive (155,185,6)、flowerbed (168,92,196)；C_CONTOUR
# 同步换实测棕 (172,116,58)。v6.40 荧光系就此退出默认。
# 未换：建筑灰 #7F7F7F（trace grey 类归属歧义——含屋顶/
# 圆盘/抗锯齿边，见台账 r106）、road_fill/sand/track 等
# 无 trace 对应类的色、禁区实填紫（独立符号，不随
# flowerbed）。bed_lav 为 r107 紫格补画的实测底色类。
PALETTES = {
    "forest": {"forest": "#FFFFFF", "open": "#FAB834",
               "veg_slow": "#CDFABE", "veg_walk": "#60CD40",
               "veg_fight": "#12AA22", "bare_rock": "#BFBFBF",
               "under_slow": "#FFFFFF", "under_fight": "#CDFABE",
               "scree": "#DCDCDC", "orchard": "#F2F7E4", "marsh": "#D9ECEA",
               "park": "#FAB834", "garden": "#9BB906", "pitch_grass": "#FAB834", "sand": "#EAD27E", "track": "#D9B98A", "water": "#04FAFC",
               "building": "#7F7F7F", "road_fill": "#E8A774",
               "paved": "#E9A877", "residential": "#9BB906",
               "campus": "#E9A877", "flowerbed": "#A85CC4",
               "island": "#9BB906", "bed_lav": "#F4D0F5",
               "construction": "#FFFFFF", "roof": "#E8E8E8",
               "storage_tank": "#FFFFFF"},
    "sprint": {"forest": "#FFFFFF", "open": "#FAB834",
               "veg_slow": "#CDFABE", "veg_walk": "#60CD40",
               "veg_fight": "#12AA22", "bare_rock": "#BFBFBF",
               "under_slow": "#FFFFFF", "under_fight": "#CDFABE",
               "scree": "#DCDCDC", "orchard": "#F2F7E4", "marsh": "#D9ECEA",
               "park": "#FAB834", "garden": "#9BB906", "pitch_grass": "#9BB906", "sand": "#EAD27E", "track": "#D9B98A", "water": "#04FAFC",
               "building": "#7F7F7F", "road_fill": "#E8A774",
               "paved": "#E9A877", "residential": "#9BB906",
               "campus": "#E9A877", "flowerbed": "#A85CC4",
               "island": "#9BB906", "bed_lav": "#F4D0F5",
               "construction": "#FFFFFF", "roof": "#E8E8E8",
               "storage_tank": "#FFFFFF"},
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
    # v6.39 抓取全量（§三）：way 改全量（含无标签要素）——旧
    # 固定标签菜单有系统性盲区：leisure=track 正规标签漏抓
    # （BCIT way 73770073）、无标签闭合环不可达（Camosun 跑
    # 道双环）。relation 多边形菜单与 node 菜单保留（relation
    # leisure 正则补 track）；无标签 way 的识别在 organize
    # 做（同心双环→跑道环带、单环→细轮廓＋计数，不静默丢
    # 弃）。完整性校验（remark/零要素判失败）在下方保留。
    q = f"""
    [out:json][timeout:90];
    (
      way({south},{west},{north},{east});
      relation({south},{west},{north},{east})["type"="multipolygon"]["natural"~"water|wood|scrub|heath|grassland|beach|sand|bare_rock|scree|wetland"];
      relation({south},{west},{north},{east})["type"="multipolygon"]["landuse"~"forest|grass|meadow|recreation_ground|cemetery|orchard|vineyard|farmland|construction|military|residential|commercial|retail|industrial|education|institutional|religious|parking|flowerbed"];
      relation({south},{west},{north},{east})["type"="multipolygon"]["leisure"~"park|pitch|common|garden|track"];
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
                if remark:
                    last_err = f"部分响应（remark: {remark[:80]}）"
                elif not elements:
                    # D5 修复（2026-11-16 故障排查）：HTTP 200、无
                    # remark、零要素是 Overpass 的确定性答复（区域
                    # 无数据，如全海洋框），重试不会改变结果——
                    # 立即报错，不再空等六轮退避（原需约 227 s）。
                    # 部分响应（remark）与网络错误仍走完整重试。
                    raise SystemExit(
                        "Overpass 返回零要素：该区域无 OSM 数据，"
                        "无法生成地图（请换有陆地/道路的区域）")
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


def _glo30_tile_name(lat, lon):
    """Copernicus DEM GLO-30 瓦片名（1°×1° 分幅，按西南角命名）。"""
    la = math.floor(lat)
    lo = math.floor(lon)
    ns = f"N{la:02d}" if la >= 0 else f"S{-la:02d}"
    ew = f"E{lo:03d}" if lo >= 0 else f"W{-lo:03d}"
    return f"Copernicus_DSM_COG_10_{ns}_00_{ew}_00_DEM"


def _glo30_sample(href, lats, lons):
    """把一个 GLO-30 COG 瓦片双线性采样到给定经纬点集上；
    无 rasterio / 读取失败 / 无效值过多时返回 None。
    与 _hrdem_sample 同套路（/vsicurl/ 窗口读 + 双线性）。"""
    try:
        import rasterio
        from rasterio.crs import CRS
        from rasterio.transform import rowcol
        from rasterio.warp import transform as _warp_transform
        from rasterio.windows import Window
    except Exception:
        return None
    lats = np.asarray(lats, dtype=float)
    lons = np.asarray(lons, dtype=float)
    try:
        with rasterio.Env(GDAL_HTTP_UNSAFESSL="YES",
                          GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                          GDAL_HTTP_TIMEOUT="60",
                          # D1 修复（2026-11-16）：补连接/低速超时，
                          # 防慢速滴漏连接把读取拖死。
                          GDAL_HTTP_CONNECTTIMEOUT="15",
                          GDAL_HTTP_LOW_SPEED_LIMIT="512",
                          GDAL_HTTP_LOW_SPEED_TIME="30",
                          CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"):
            with rasterio.open("/vsicurl/" + href) as ds:
                nodata = ds.nodata
                X, Y = _warp_transform(CRS.from_epsg(4326), ds.crs,
                                       lons.tolist(), lats.tolist())
                rows, cols = rowcol(ds.transform, X, Y)
                rows = np.asarray(rows, dtype=float)
                cols = np.asarray(cols, dtype=float)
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
        good = grid[~bad]
        if len(good) == 0:
            return None
        grid = np.where(bad, float(good.mean()), grid)
    return grid


def fetch_elevation_glo30(proj, half_w, half_h):
    """Copernicus DEM GLO-30（30 米 DSM）采样到本地网格；无覆盖/
    缺依赖/失败返回 None（调用方回退 SRTM，绝不因此中断出图）。

    数据：Copernicus DEM GLO-30（ESA/Airbus，TanDEM-X 衍生，开放
    许可），托管于 AWS 公开桶 copernicus-dem-30m，匿名 COG 窗口
    读取——只取图幅覆盖到的字节（北京奥森框实测约 3.5 秒），无需
    账号。网格步长约 28 米（不细于原生 1 角秒采样，避免虚增分辨
    率），大图幅时放大步长封顶格数。环境变量 ORIMAP_GLO30_BASE
    可改桶地址（镜像/测试用）。
    """
    try:
        import rasterio  # noqa: F401
    except Exception:
        return None
    base = os.environ.get(
        "ORIMAP_GLO30_BASE",
        "https://copernicus-dem-30m.s3.amazonaws.com").rstrip("/")
    step = max(28.0, 2 * half_w / 340, 2 * half_h / 300)
    nx = int(2 * half_w / step) + 1
    ny = int(2 * half_h / step) + 1
    xs = np.linspace(-half_w, half_w, nx)
    ys = np.linspace(-half_h, half_h, ny)
    lats = np.empty((ny, nx))
    lons = np.empty((ny, nx))
    for j, y in enumerate(ys):
        for i, x in enumerate(xs):
            lats[j, i], lons[j, i] = proj.inverse(x, y)
    tiles = {}
    for j in range(ny):
        for i in range(nx):
            key = (math.floor(lats[j, i]), math.floor(lons[j, i]))
            tiles.setdefault(key, []).append((j, i))
    grid = np.full((ny, nx), np.nan)
    for key in sorted(tiles):
        name = _glo30_tile_name(*key)
        href = f"{base}/{name}/{name}.tif"
        pts = tiles[key]
        vals = _glo30_sample(href,
                             np.array([lats[j, i] for j, i in pts]),
                             np.array([lons[j, i] for j, i in pts]))
        if vals is None:
            return None
        for (j, i), v in zip(pts, vals):
            grid[j, i] = v
    bad = ~np.isfinite(grid)
    if float(bad.mean()) > 0.35:
        return None
    if bad.any():
        grid = np.where(bad, float(np.nanmean(grid)), grid)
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
                          GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                          # D1 修复（2026-11-16 故障排查）：连接/低速超时，
                          # 连接不死不活时让读取抛错、落入高程回退链，
                          # 不再无限挂起（此前本函数无任何超时）。
                          GDAL_HTTP_CONNECTTIMEOUT="15",
                          GDAL_HTTP_TIMEOUT="120",
                          GDAL_HTTP_LOW_SPEED_LIMIT="512",
                          GDAL_HTTP_LOW_SPEED_TIME="30",
                          CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"):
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
    dsm = dtm = None
    for _try in range(3):
        # HRDEM 采样是网络读，偶发失败（2026-11-18 一天两次
        # 令整段低带静默跳过）——重试三次再降级。
        dsm = _hrdem_sample(assets["dsm"], proj, xs, ys)
        dtm = _hrdem_sample(assets["dtm"], proj, xs, ys)
        if dsm is not None and dtm is not None:
            break
        if _try < 2:
            print(f"  HRDEM DSM/DTM 第 {_try + 1} 次读取失败，"
                  "5s 后重试…")
            time.sleep(5)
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
    """高程入口：HRDEM（加拿大）优先，其次 Copernicus DEM GLO-30
    （v6.35 起为加拿大以外默认），两者都失败才回退 SRTM。
    返回 (xs, ys, grid, source)。"""
    got = fetch_elevation_hrdem(proj, half_w, half_h)
    if got is not None:
        xs, ys, grid = got
        return xs, ys, grid, "hrdem"
    try:
        got = fetch_elevation_glo30(proj, half_w, half_h)
    except Exception:
        got = None
    if got is not None:
        xs, ys, grid = got
        return xs, ys, grid, "glo30"
    print("  GLO-30 获取失败（网络不通/瓦片缺失），回退 SRTM 高程…")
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
    """禁区判定（ISOM 紫色）：军事区，以及明确标了
    禁止进入（access=no）的土地利用或休闲面。

    v6.39 施工换根：landuse=construction 不再判禁区——施工
    是临时状态，旧版走 oob 在短距离图上被画成实心紫、误读
    为永久 520（BCIT/Downtown/Central Park 三见）。施工面
    改由 classify_area 判 "construction" 类，渲染为紫色斜
    纹 + 细紫边（临时禁区口径），永不实心填充。

    v6.28 收口：access=private 不再直接判禁区。四地对照实测
    （Stanley / QE / Trout Lake / BC Children）里，GVOC 成品
    图对私立学校校园、私有停车场一律按普通地面（硬地/草地）
    绘制、不涂紫；access=private 在 OSM 里只是「产权私有」
    的常态标注（学校、医院、停车场几乎全带），整面涂紫会
    把半个城区染成禁区。这类面改走 classify 正常绘制，并
    记入实勘明细的疑似禁区候选请现场确认（见 organize）。"""
    lu = tags.get("landuse", "")
    if lu == "construction":
        return False    # 施工面永不走 oob 实心紫（v6.39，见上）
    if lu == "military":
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


def _sea_fill_map(areas, frame_area, frame_poly=None):
    """水面填充/导出的「裁海」映射（v6.31；v6.39 海岸换根）：
    {id(原子多边形): [裁后子多边形,...]}，只含面积超过图幅
    5% 的水子多边形。

    净化并集此前只用于掩膜与裁切；渲染填充用的是原始水面，
    而水层 z=1 画在林地（z=0.4）与冠层（z=0.5）之上——海岸线
    推导的错误闭合一旦整框盖住陆地，整片陆地会被刷成水蓝
    (Stanley 二轮拆解，2026-11-12：水蓝占图幅 61.8%，园内
    林地采样点全蓝）。v6.28 拆解曾误判「陆地层会盖住假海」：
    只有同为 z=1 的公园/开阔/铺地面盖得住，林地与冠层盖不住。

    v6.31 修法：把每个大水面候选按「全部非水面陆地面的并
    集」裁切。但该口径三轮复发（v6.39 §二）：无 OSM 面的陆
    地（Stanley 公园腹地、downtown 街区内部）不在并集里，
    不受保护，假海候选在这些地方照样刷蓝——实测 Stanley
    框裁后仍有 ≈4.4% 图幅的陆地被误涂（最大一块 45 ha 在
    公园南岸/downtown 水岸陆侧）。

    v6.39 换根：陆地改由海岸线定义——海岸线推导的海面之
    外即陆地。框内的大水面候选（海岸线推导海面与 OSM 大
    水面同在此列）互相重叠时，取其**共识交集**为真海：
    Stanley 实测 4 个大候选里形状正确的那个（占框 63.1%）
    与 3 个错误闭合（92.7%–100%）的交集占框 55.7%，公园
    腹地与水岸陆侧均在交集之外；单个候选时交集即其本身
    （内陆大湖行为不变）。裁切陆地 =（框 − 共识海）∪ 非
    水 OSM 面并集。共识不成立（多候选交集为空或不足最小
    候选的 25%，如互不重叠的多个大湖）时回退 v6.31 口径，
    只用 OSM 陆地并集裁。frame_poly 缺省（旧调用）同样回
    退旧口径。裁切只裁水面，陆地面本身不动（Jericho 边
    界：码头/沙滩面不被裁）。"""
    try:
        from shapely.ops import unary_union as _uu
        land = [q for k, p in areas if k != "water"
                for q in (list(p.geoms) if isinstance(p, MultiPolygon)
                          else [p])
                if q.is_valid and not q.is_empty]
        big = [q for k, p in areas if k == "water"
               for q in (list(p.geoms) if isinstance(p, MultiPolygon)
                         else [p])
               if q.is_valid and not q.is_empty
               and q.area > 0.05 * frame_area]
        land_u = _uu(land) if land else None
        # 海岸共识陆侧（v6.39）：框 − 共识海，与 OSM 陆地并集取并集
        if frame_poly is not None and len(big) >= 2:
            try:
                _cons = big[0]
                for _q in big[1:]:
                    _cons = _cons.intersection(_q)
                if _cons is not None and not _cons.is_empty \
                        and _cons.area >= 0.25 * min(q.area for q in big):
                    _coast_land = frame_poly.difference(_cons)
                    if not _coast_land.is_empty:
                        land_u = _coast_land if land_u is None \
                            else _uu([land_u, _coast_land])
            except Exception:
                pass
        if land_u is None:
            return {}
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


def _island_cut_areas(areas, frame_area):
    """水面内岛落陆面（v6.39 §二）：落在水面内的非水面（岛）
    此前在渲染时被水盖住或只剩描线（Jericho 吞岛、Central
    Park 只描线、Sumas 幽灵岛——同一根：水面填充不挖岛、
    且面渲染只描外环不理内环）。修法：把完全落在水面内的
    陆地面从水面几何里挖除（difference 出内环），渲染端
    水面改走复合路径（外环＋内环）使洞真正露底，岛按自身
    类别落色（见 draw_map 水面分支）。

    判据（逐个水面判定，不用全体水面并集）：陆地面的代表
    点在该水面内、且交集 ≥ 自身面积 90%、且面积 ≤ 水面
    50%。两道防假海守卫（Stanley 首测教训：错误闭合的假
    海面覆盖全框时，公园整面会被误判成「岛」、园内真湖
    反被岛屿并集吞掉）：
    - 含陆地代表点 >30 个的大水面是假海候选（实测错误闭
      合含 ~500 个、真海面 22 个），不作挖岛对象；
    - 陆地面若完整包住另一块水面（≥100 m²），它是陆块
      本体（公园包住园内湖），不是岛，不作岛候选。
    sand/marsh 不作岛候选：两者与水面的重叠另有专门口径
    （潮滩下延/沼泽岸侧裁，见 organize 沙面段）。返回新
    areas（水面被挖洞者替换，其余原样），失败原样返回。"""
    try:
        land_pts = _land_rep_points(areas)
        water_subs = []
        for _wi, (k, p) in enumerate(areas):
            if k != "water":
                continue
            for q in (list(p.geoms) if isinstance(p, MultiPolygon)
                      else [p]):
                if q.is_valid and not q.is_empty:
                    water_subs.append((_wi, q))
        if not water_subs:
            return areas
        land_subs = []
        for k, p in areas:
            if k in ("water", "sand", "marsh"):
                continue
            for q in (list(p.geoms) if isinstance(p, MultiPolygon)
                      else [p]):
                if q.is_valid and not q.is_empty and q.area >= 1.0:
                    land_subs.append(q)
        # 陆块守卫：包住别的水面的陆地面不是岛
        def _is_landmass(q):
            for _wi2, w2 in water_subs:
                if w2.area >= 100.0 and q.contains(
                        w2.representative_point()) \
                        and q.intersection(w2).area >= 0.95 * w2.area:
                    return True
            return False

        cut_by_idx = {}
        for wi, w in water_subs:
            if w.area > 0.05 * frame_area:
                _n_in = sum(1 for pt in land_pts if w.contains(pt))
                if _n_in > 30:
                    continue        # 假海候选：不挖岛
            for q in land_subs:
                try:
                    if q.area > 0.5 * w.area:
                        continue
                    if not w.contains(q.representative_point()):
                        continue
                    if q.intersection(w).area < 0.9 * q.area:
                        continue
                    if _is_landmass(q):
                        continue
                    cut_by_idx.setdefault(wi, []).append(q)
                except Exception:
                    continue
        if not cut_by_idx:
            return areas
        from shapely.ops import unary_union as _uu
        out = []
        for wi, (k, p) in enumerate(areas):
            if k != "water" or wi not in cut_by_idx:
                out.append((k, p))
                continue
            try:
                c = p.difference(_uu(cut_by_idx[wi]))
                if not c.is_valid:
                    c = c.buffer(0)
                if c.is_empty:
                    out.append((k, p))   # 挖空属异常：保留原面
                else:
                    out.append((k, c))
            except Exception:
                out.append((k, p))
        return out
    except Exception:
        return areas


def _ring_polygon(coords):
    """闭合/近闭合折线 → 面（近闭合者补首点闭合）；无效返回 None。"""
    try:
        cs = list(coords)
        if len(cs) < 4:
            return None
        if cs[0] != cs[-1]:
            cs = cs + [cs[0]]
        p = Polygon(cs)
        if not p.is_valid:
            p = p.buffer(0)
        return p if (p is not None and not p.is_empty) else None
    except Exception:
        return None


def _track_annulus(coords, width_m=7.0):
    """跑道环带面（v6.39 §三）：闭合环 → 外环与内缩环之间的
    环带。环按外缘解释：内环 = 外面内缩 width_m（标准跑道
    带宽 5–9 m，Camosun 双环实测 5–6.5 m，取 7 m）。内缩
    后面积不足外面 25%（细长/小环不合外缘解释）时改按中
    线解释：外扩/内缩各半宽。再失败返回 None（调用方回
    退普通线画法）。"""
    p = _ring_polygon(coords)
    if p is None or p.area < 100.0:
        return None
    try:
        inner = p.buffer(-width_m)
        if inner is not None and inner.is_valid \
                and not inner.is_empty \
                and inner.area >= 0.25 * p.area:
            ann = p.difference(inner)
            return ann if ann.is_valid and not ann.is_empty else None
        outer = p.buffer(width_m / 2.0)
        inner2 = p.buffer(-width_m / 2.0)
        if inner2 is None or inner2.is_empty or not inner2.is_valid:
            return None
        ann = outer.difference(inner2)
        return ann if ann.is_valid and not ann.is_empty else None
    except Exception:
        return None


def classify_area(tags):
    """返回地物类别名（颜色在渲染时按风格调色板决定）。"""
    nat = tags.get("natural", "")
    lu = tags.get("landuse", "")
    le = tags.get("leisure", "")
    if nat == "water" or tags.get("waterway") == "riverbank":
        return "water"
    if nat == "wetland":
        return "marsh"              # 沼泽（ISOM：浅蓝底 + 蓝线纹）
    if lu == "construction":
        # 施工地（v6.39 §五）：独立类别，渲染紫斜纹 + 细紫
        # 边（临时禁区），永不实心紫（见 _is_oob 换根说明）。
        return "construction"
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
    if le == "garden":
        # 花园独立成类（v6.52 临摹修复）：旧版与 park 混同
        # 平涂 401 黄；成图口径为橄榄绿种植面＋紫格床芯
        # （见 draw_map 的 garden 分支）。
        return "garden"
    if le in ("park", "common") or lu in ("recreation_ground", "cemetery"):
        return "park"
    if le == "track":
        # 跑道关系面（v6.39 §三）：multipolygon 的内外环经
        # _relation_polygon 挖洞后即环带本体，按 track 类
        # 落图（碎石/土色带面＋黑边，见 draw_map）。way 形
        # 式的 track 在 organize 另行拦截成环带，不走这里。
        return "track"
    if le == "pitch":
        # 球场优先于建成区口径（v6.27 加固）：pitch 要素若
        # 同时挂了 amenity=school / landuse=education（学校
        # 操场常见），旧顺序会先命中 paved 画成米色硬地。
        # v6.39 §五 surface 分流（候选 A）：此前 classify 对
        # pitch 一律返回 "open"、surface 完全未参与——BCCH
        # 拆解所称「分流已生效」实测只是其草地球场恰与 open
        # 同色、沥青/碎石场并无分流（Central Park 沥青网球
        # 场被平涂 401 即此根）。现按整场 surface 标签分流，
        # 整场标签必须被尊重（Trout Lake 棒球内场整场
        # fine_gravel 不得平涂 401）：
        #   沥青/混凝土/铺装类 → paved（501 铺装面）
        #   沙 / 红土(clay)    → sand
        #   碎石类             → scree（209 碎石面，本引擎
        #                        既有碎石类别，非 sand 近亲色）
        #   草/人工草/无标签/其他 → open（401）
        _surf = str(tags.get("surface") or "").strip().lower()
        if _surf in ("asphalt", "concrete", "concrete:plates",
                     "concrete:lanes", "paved", "paving_stones",
                     "sett", "cobblestone", "unhewn_cobblestone",
                     "bricks", "brick", "metal", "wood", "tiles",
                     "tartan", "rubber", "acrylic"):
            return "paved"
        if _surf in ("sand", "clay"):
            return "sand"
        if _surf in ("gravel", "fine_gravel", "pebblestone",
                     "compacted", "crushed_limestone", "rock",
                     "woodchips", "dirt", "earth", "ground",
                     "mud", "unpaved"):
            return "scree"
        # 草地球场独立成类（v6.52 临摹修复，QE 成图实证）：
        # GVOC 口径草坪球场（保龄球绿地/推杆果岭）画橄榄绿
        # #9ABA00 而非 401 黄；forest 调色板把 pitch_grass
        # 仍映射黄（林地口径不变），仅 sprint 生效。
        # 项目分流（r103，乙组 5）：v6.52 橄榄口径本为修
        # 剪草坪小场（保龄球绿地/果岭），落地后所有草地球
        # 场被一并涂深橄榄——Nat Bailey 棒球场 1.1 ha 整
        # 面橄榄、成图读 401 黄（NE 窗同窗实证）。橄榄只
        # 留修剪草坪项目，其余（棒球/足球/无标签）归 401。
        _sport = str(tags.get("sport") or "").strip().lower()
        if _sport not in ("bowls", "lawn_bowls", "golf",
                          "croquet", "boules"):
            return "open"
        return "pitch_grass"
    if lu == "residential":
        # 住宅用地独立成类（v6.33，Grousewoods 盲考）：短距离
        # 式样下是禁入私有地（ISSprOM 520），不能与可通行的
        # 铺装地混同；林地式样仍作建成区底色（调色板同 paved）。
        return "residential"
    if lu == "flowerbed" or le == "flowerbed":
        # 花坛/花箱（v6.36，E1）：独立成类——禁入处理（紫）
        # ＋硬边成线（渲染端描黑边），不再无声消失（UBC 红
        # 圈实测旧版整类漏画）。须在下方 paved 分支之前判。
        return "flowerbed"
    if lu in ("education", "institutional") \
            or tags.get("amenity") in ("university", "school",
                                       "hospital", "college"):
        # 校园/机构用地（v6.36，漏林修复）：amenity=university
        # 这类「容器型用地」不是铺装面——UBC 校园面达 2.65
        # km²，旧版归 paved 后果有三：①被用作冠层掩膜，面内
        # 真实林地的林冠面被整片剔除（East Mall 林块漏画的
        # 直接原因）；②公园让位时把面内公园减掉、自身以大
        # 面优先序压在小地物上，整块呈空白米色；③面内单株
        # 树按 paved 规则被拦。改判 campus：底色与 paved 同
        # （无覆盖处仍读作建成区地面），但只作背景层（画在
        # 冠层之下）、不进冠层掩膜、不参与公园让位减法。
        return "campus"
    if lu in ("commercial", "retail", "industrial",
              "civic_admin", "religious", "parking") \
            or tags.get("amenity") in ("parking",):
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
    # v6.36（P1）：path/footway/cycleway/bridleway 的回退线型
    # 改实线——505 本就是实线符号，旧版一律虚线是先验错误
    # （有六级定级时走 LEVEL_STYLE，本表只作未定级回退）。
    "path": (0.5, 0.5, "#000000", "#000000", None),
    "footway": (0.7, 0.7, "#000000", "#000000", None),
    "cycleway": (0.7, 0.7, "#000000", "#000000", None),
    "bridleway": (0.7, 0.7, "#000000", "#000000", None),
    # steps 不再走线型表：v6.36 起由 draw_map 的 532 专用
    # 绘制（双边线＋横杠、真实宽度）接管，旧 (1.6, 1.6) 粗
    # 虚线（红圈实测呈黑色斜叉、非标准符号）已废除。
}
PATH_CLASSES = {"path", "footway", "cycleway", "bridleway", "track", "steps"}

# 车行道类别默认地面宽（米，v6.36 真宽带口径）：width 标签
# 缺失时（覆盖率约 0.2%）按类别典型路宽出真宽带，总宽下限
# 0.58 mm 纸面（ISOM 502 口径）。建模默认值、非实测——
# 审计表注明。
ROAD_GROUND_W_M = {"motorway": 11.0, "trunk": 11.0,
                   "primary": 8.5, "secondary": 7.5,
                   "tertiary": 6.5, "residential": 5.5,
                   "unclassified": 5.5, "service": 3.5,
                   "living_street": 5.0, "pedestrian": 4.0,
                   "track": 3.0}

# 六级分类线型（v6.20）：定级规则在 generalisation.
# classify_road_level；这里只定图面表达，全部取 ISOM/
# ISSprOM 既有线型体系，不发明新颜色（⑤的灰取图面既有
# 中性灰）。格式同 ROAD_STYLE：(套边宽, 路面宽, 套边色,
# 路面色, 虚线)，单位 pt。①级不用本表（沿用 ROAD_STYLE
# 按 highway 分型的 502/503/504 道路符号）。
LEVEL_STYLE = {
    2: (2.6, 1.8, "#000000", "#FFFFFF", None),          # ②宽阔步道：窄车道式（ISOM 504 系）
    3: (0.75, 0.75, "#000000", "#000000", None),         # ③标准步道（ISSprOM 505 实线；v6.36 翻转——旧注「505 虚线」系误标，505 本为实线）
    4: (0.6, 0.6, "#000000", "#000000", (2.4, 1.7)),     # ④不明显小径（ISOM 506 细虚线）
    5: (0.6, 0.6, "#7F7F7F", "#7F7F7F", (2.4, 1.7)),     # ⑤可能无法通行：灰色 506 式虚线
    6: (0.6, 0.6, "#000000", "#000000", (0.8, 1.8)),     # ⑥疑似路径：点线（最弱表达）
}


def _r112_stage_dump(tag, areas, canopy):
    """r112 诊断插桩（env ORIMAP_R112_DUMP=前缀才动）：
    把 organize 阶段快照（kind＋WKB）落盘，供残差
    ⑯⑲逐阶段定点。默认关、零行为影响。"""
    import os as _os112
    _d = _os112.environ.get("ORIMAP_R112_DUMP")
    if not _d:
        return
    try:
        import pickle as _pk112

        def _ser(_lst):
            return [(k, p.wkb_hex if p is not None
                     else None)
                    for k, p in (_lst or [])]
        with open(f"{_d}_{tag}.pkl", "wb") as _f:
            _pk112.dump({"areas": _ser(areas),
                         "canopy": _ser(canopy)}, _f)
    except Exception:
        pass


class OrgResult(tuple):
    """organize() 的具名返回（治理 G1 适配层）：仍是 15 元组、
    旧调用点可照常解包，新代码可按名取字段。"""
    _fields = ("areas", "buildings", "roads", "waters_line",
               "barriers", "feature_pts", "points", "railways",
               "powerlines", "cliffs", "bridges", "peaks", "oob",
               "aerialways", "meta")

    def __new__(cls, items):
        return super().__new__(cls, tuple(items))


for _i, _f in enumerate(OrgResult._fields):
    setattr(OrgResult, _f, property(lambda self, i=_i: self[i]))
del _i, _f


def organize(elements, proj, half_w, half_h):
    areas, buildings, roads, waters_line, barriers = [], [], [], [], []
    labels = []                  # 地名注记候选（v6.32）：(x, y, 名, 优先级, 面积)
    area_meta = []               # 与 areas 平行（v6.19）：植被证据/可信度
    road_meta = []               # 与 roads 平行（v6.19）：弱标签标记

    def _smooth_bed_poly(poly):
        """园床轮廓平滑（v6.48 合并批次）：OSM 花坛面多为
        粗折线/矩形块，成图园床为平滑曲线。Chaikin ×2 +
        面积守卫 [0.8, 1.2]，超限回退原面；仅 flowerbed
        类调用（硬质面/建筑不平滑）。"""
        def _chaikin(coords, iters=2):
            pts = list(coords)
            for _ in range(iters):
                out = [pts[0]]
                for i in range(len(pts) - 1):
                    (x0, y0), (x1, y1) = pts[i], pts[i + 1]
                    out.append((0.75 * x0 + 0.25 * x1,
                                0.75 * y0 + 0.25 * y1))
                    out.append((0.25 * x0 + 0.75 * x1,
                                0.25 * y0 + 0.75 * y1))
                out.append(pts[-1])
                pts = out
            return pts
        try:
            parts = list(poly.geoms) if isinstance(
                poly, MultiPolygon) else [poly]
            done = []
            for p in parts:
                ring = _chaikin(list(p.exterior.coords))
                if len(ring) < 4:
                    done.append(p)
                    continue
                np_ = Polygon(ring)
                if np_.is_valid and not np_.is_empty and \
                        0.8 <= np_.area / p.area <= 1.2:
                    done.append(np_)
                else:
                    done.append(p)
            if len(done) == 1:
                return done[0]
            return MultiPolygon(done)
        except Exception:
            return poly

    park_body_src = []   # 主体公园源面留存（r109）：见
    # 函数尾 park_body 构造注

    def _add_area(kind, poly, tags=None):
        if kind == "park" and poly is not None \
                and not poly.is_empty:
            # 公园主体边界留存（r109）：organize 之后
            # park 面被差分切碎（r108 两版语境门基质
            # 失败实证），点屏语境门须用源头未切的公
            # 园源面判帧内主体/帧外语境——在此收齐全
            # 部 park 源多边形，函数尾拼主体。
            park_body_src.append(poly)
        if kind == "flowerbed":
            poly = _smooth_bed_poly(poly)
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
    track_lines = []         # leisure=track 线（v6.39）：环→环带面，开放线→道路
    bare_rings = []          # 无标签闭合/近闭合环（v6.39）：尾部几何识别（双环→跑道、单环→轮廓＋计数）
    pool_polys = []          # 泳池面 (poly, coords)：成片判定后统一分类
    points = []              # 点地物 (x, y, kind)：tree/bench/drinking_water
    parking_omitted = {"parking_space": 0, "parking_aisle": 0}
    drinking_water_n = 0     # 饮水点省略计数（v6.39 §七：不上图面）
    path_lines = []          # 用于找检查点候选（小径/步道折线）
    feature_pts = []         # (x, y, 说明)
    vertex_count = {}
    # 保护区面预扫（修复批 3，2026-11-19 线状显著性）：
    # 与自然保护区边界重合的闭合围栏环是管理边界、不
    # 是选手参照物——成图整环省略（QE 观景点土丘劈柴
    # 栏环 vs nature_reserve 同节点环实证）。先把保护
    # 区面收齐，围栏分支按几何重合判定。
    reserve_polys = []
    for _el in elements:
        if _el.get("type") != "way":
            continue
        _tg = _el.get("tags", {})
        if _tg.get("leisure") == "nature_reserve" or \
                _tg.get("boundary") == "protected_area":
            _rc = way_coords(_el, proj)
            if len(_rc) >= 4 and _rc[0] == _rc[-1]:
                try:
                    _rp0 = Polygon(_rc)
                    if _rp0.is_valid and _rp0.area > 0:
                        reserve_polys.append(_rp0)
                except Exception:
                    pass
    reserve_fence_dropped = 0
    # 停车场面预扫（r90 自查：餐厅东 access 路被误标
    # parking_aisle 而整段省略——Lijian 红圈「两条路
    # 消失」之一）：aisle 省略只对真在停车场面内的车
    # 道成立；先把 amenity=parking 面收齐，aisle 分支
    # 按几何判定，面外的 aisle 是被误标的通行路、照
    # 常进道路。同一份面清单经 org_meta 交主程序，供
    # 树选画拦截（停车场内不画树圈，忽略原则）。
    parking_polys = []
    # 分隔带面（T-2 裁定，2026-11-20）：停车场
    # relation 的 inner 成员即分车带/分隔带——r91
    # 前预扫只拼外环，分隔带在树拦截里只能按填洞
    # 版整场处理。内环单独拼环成面，经 org_meta
    # 交主程序：分隔带上的树放出整场拦截、按单棵
    # 大树原则选画（铺装本体上的树仍挡）。
    parking_dividers = []

    def _assemble_rings(_chains):
        """端点拼合链成闭合环（与下方外环拼合同
        口径，端点距 ²≤4.0 视为接续）。"""
        _rings = []
        _guard = 0
        while _chains and _guard < 200:
            _guard += 1
            _ch = _chains.pop(0)
            _grew = True
            while _grew and _chains:
                _grew = False
                for _i, _o in enumerate(_chains):
                    if (_ch[-1][0] - _o[0][0]) ** 2 \
                            + (_ch[-1][1] - _o[0][1]) ** 2 \
                            <= 4.0:
                        _ch = _ch + _o[1:]
                        _grew = True
                    elif (_ch[-1][0] - _o[-1][0]) ** 2 \
                            + (_ch[-1][1] - _o[-1][1]) ** 2 \
                            <= 4.0:
                        _ch = _ch + _o[-2::-1]
                        _grew = True
                    elif (_ch[0][0] - _o[-1][0]) ** 2 \
                            + (_ch[0][1] - _o[-1][1]) ** 2 \
                            <= 4.0:
                        _ch = _o + _ch[1:]
                        _grew = True
                    elif (_ch[0][0] - _o[0][0]) ** 2 \
                            + (_ch[0][1] - _o[0][1]) ** 2 \
                            <= 4.0:
                        _ch = _o[::-1] + _ch[1:]
                        _grew = True
                    if _grew:
                        _chains.pop(_i)
                        break
            if len(_ch) >= 4 and (_ch[0][0] - _ch[-1][0]) ** 2 \
                    + (_ch[0][1] - _ch[-1][1]) ** 2 <= 4.0:
                _rings.append(_ch)
        return _rings

    for _el in elements:
        if _el.get("type") != "way":
            continue
        _tg = _el.get("tags", {})
        if _tg.get("amenity") == "parking":
            _rc = way_coords(_el, proj)
            if len(_rc) >= 4 and _rc[0] == _rc[-1]:
                try:
                    _pp0 = Polygon(_rc)
                    if _pp0.is_valid and _pp0.area > 0:
                        parking_polys.append(_pp0)
                except Exception:
                    pass
    # 大型停车场常以 multipolygon relation 绘制（QE
    # 山顶停车场实证：relation 外环涵盖整个场区）——
    # 只收 way 会整场漏掉，aisle 判定与树拦截双失。
    # 按端点拼合 outer 成员链成环。
    for _el in elements:
        if _el.get("type") != "relation":
            continue
        if _el.get("tags", {}).get("amenity") != "parking":
            continue
        _chains = []
        for _m in _el.get("members", []):
            if _m.get("role") not in ("outer", ""):
                continue
            _mg = _m.get("geometry") or []
            if len(_mg) >= 2:
                _chains.append([proj(_g["lat"], _g["lon"])
                                for _g in _mg])
        _guard = 0
        while _chains and _guard < 200:
            _guard += 1
            _ch = _chains.pop(0)
            _grew = True
            while _grew and _chains:
                _grew = False
                for _i, _o in enumerate(_chains):
                    if (_ch[-1][0] - _o[0][0]) ** 2 \
                            + (_ch[-1][1] - _o[0][1]) ** 2 \
                            <= 4.0:
                        _ch = _ch + _o[1:]
                        _grew = True
                    elif (_ch[-1][0] - _o[-1][0]) ** 2 \
                            + (_ch[-1][1] - _o[-1][1]) ** 2 \
                            <= 4.0:
                        _ch = _ch + _o[-2::-1]
                        _grew = True
                    elif (_ch[0][0] - _o[-1][0]) ** 2 \
                            + (_ch[0][1] - _o[-1][1]) ** 2 \
                            <= 4.0:
                        _ch = _o + _ch[1:]
                        _grew = True
                    elif (_ch[0][0] - _o[0][0]) ** 2 \
                            + (_ch[0][1] - _o[0][1]) ** 2 \
                            <= 4.0:
                        _ch = _o[::-1] + _ch[1:]
                        _grew = True
                    if _grew:
                        _chains.pop(_i)
                        break
            if len(_ch) >= 4 and (_ch[0][0] - _ch[-1][0]) ** 2 \
                    + (_ch[0][1] - _ch[-1][1]) ** 2 <= 4.0:
                try:
                    _pp0 = Polygon(_ch)
                    if _pp0.is_valid and _pp0.area > 0:
                        parking_polys.append(_pp0)
                except Exception:
                    pass
        # 内环（分隔带/分车带）拼环成面（T-2）：
        # 与外环同口径拼合，成面交 org_meta。
        _ichains = []
        for _m in _el.get("members", []):
            if _m.get("role") != "inner":
                continue
            _mg = _m.get("geometry") or []
            if len(_mg) >= 2:
                _ichains.append([proj(_g["lat"], _g["lon"])
                                 for _g in _mg])
        for _ring in _assemble_rings(_ichains):
            try:
                _dp0 = Polygon(_ring)
                if _dp0.is_valid and _dp0.area > 0:
                    parking_dividers.append(_dp0)
            except Exception:
                pass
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
                # 饮水点不上图面（v6.39 §七，Downtown D6）：低
                # 参照价值点，显著性过滤——从绘制集（points）
                # 剔除，只保留 feature_pts 候选与省略计数（有据
                # 省略，日志计数在 main）。旧版蓝点自创字形废除。
                drinking_water_n += 1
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
        if tags.get("leisure") == "track":
            # 跑道（v6.39 §三）：旧抓取菜单漏 leisure=track
            # （BCIT way 73770073），分类也无此入口。收集后
            # 在尾部统一处理：闭合/近闭合环→环带面，开放线
            # →按 highway=track 同口径进道路（普通小径画法）。
            track_lines.append(coords)
            continue
        if tags.get("amenity") == "parking_space":
            # 逐车位不落图（v6.39 §五，停车场口径）：全量抓
            # 取后 amenity=parking_space 的逐车位 way 会进来
            # （BCIT 实测 599 个）——分类层在此过滤、有据省
            # 略并计数，不在 draw 层硬删；停车场本体
            # （amenity=parking 面）照旧走 paved 铺装底，隔离
            # 带等独立面照常绘制。
            parking_omitted["parking_space"] += 1
            continue
        if tags.get("service") == "parking_aisle" \
                or tags.get("highway") == "parking_aisle":
            # 车道线不落图（同上）：parking_aisle 现以
            # highway=service + service=parking_aisle 进来
            # （BCIT 91 段），旧版当普通服务路逐条画线。
            # r90 限定：省略只对真在停车场面内的车道成
            # 立——面外者是被误标的通行路（如 QE 餐厅东
            # access 路，destination=Seasons），照常进道
            # 路（落入下方 highway 分支按 service 定级）。
            _aisle_in = True
            if parking_polys and len(coords) >= 2:
                try:
                    from shapely.ops import \
                        unary_union as _uu_pk
                    _pk_u = _uu_pk([_pp.buffer(3.0)
                                    for _pp in parking_polys])
                    _al = LineString(coords)
                    _aisle_in = _al.length > 0 and \
                        _al.intersection(_pk_u).length \
                        >= 0.8 * _al.length
                except Exception:
                    _aisle_in = True
            if _aisle_in:
                parking_omitted["parking_aisle"] += 1
                continue
        if "building" in tags:
            if closed:
                poly = Polygon(coords)
                if tags.get("man_made") == "storage_tank" \
                        or tags.get("building") == "storage_tank":
                    # 储罐不作建筑（v6.39 §八）：圆罐旧版进
                    # buildings 后被填成黑圆盘；改走
                    # storage_tank 类——灰色轮廓、不填黑。
                    _add_area("storage_tank", poly, tags)
                elif tags.get("building") == "roof":
                    # 只有屋顶不是建筑（v6.39 §八，QE 凉棚）：
                    # 分流为浅灰轮廓类 roof，不填建筑色。
                    _add_area("roof", poly, tags)
                else:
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
            # v6.40 起容器连标签登记（球场类型分流要用
            # golf:course / access / 面积，见尾部判定）。
            golf_course_polys.append((Polygon(coords), tags))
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
        if tags.get("man_made") == "cutline":
            # 林间通道/作业痕迹（ISOM 508，v6.37）：无清晰
            # 可跑小径的线状痕迹，进道路记录走 508 符号。
            roads.append(("cutline", coords))
            road_meta.append({
                "highway": "cutline", "weak": False,
                "surface": None, "width": None,
                "trail_visibility": None, "access": None,
                "tracktype": None, "sac_scale": None,
                "disused": None, "abandoned": None,
                "bridge": None, "name": tags.get("name")})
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
                "service": tags.get("service"),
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
                "abandoned": tags.get("abandoned"),
                # v6.37 双轴记录补字段：桥梁（连接语法判桥）
                # 与名称（命名路线 = 明显程度证据）
                "bridge": tags.get("bridge"),
                # r90：步行/骑行显式放行是「车辆受限、行人
                # 通行」的证据，后勤车道省略不得据此误杀
                # （QE 餐厅东 driveway+access=no+foot=yes
                # 实证——成图照画、Lijian 红圈点名消失）。
                "foot": tags.get("foot"),
                "bicycle": tags.get("bicycle"),
                # r103 双幅路合并（乙组 4）要单行证据。
                "oneway": tags.get("oneway"),
                "name": tags.get("name")})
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
            # v6.34 水系分级（审计 R23）：间歇/季节性 → 306；
            # river 或 width 标签 ≥2 m → 304；其余（stream/
            # ditch/drain/canal 无宽可考）→ 305 保守小级。
            # 旧版不分级、渲染一律 0.56 mm 粗线（规范小水道
            # 0.18–0.21 mm 的约 3 倍），小水沟画成大河。
            _ww = tags.get("waterway")
            _wval = None
            if tags.get("width"):
                try:
                    _wval = float(str(tags["width"]).split()[0]
                                  .replace(",", "."))
                except Exception:
                    _wval = None
            if _interm:
                _wcls = "306"
            elif _ww == "river" or (_wval is not None and _wval >= 2.0):
                _wcls = "304"
            else:
                _wcls = "305"
            waters_line.append((coords, _interm, _wcls))
            continue
        if tags.get("handrail") == "yes" and \
                tags.get("highway") in ("steps", "footway", "path"):
            # 护栏（v6.44，QE 红圈 R7）：台阶/步道上的扶手
            # 是特殊地物——另存 barriers 走围栏线型绘制；
            # 不加 continue，本段仍按道路处理。
            barriers.append(("handrail", coords))
        if tags.get("barrier"):
            if tags.get("barrier") == "fence" and closed \
                    and reserve_polys:
                # 保护区边界围栏环省略（修复批 3）：闭
                # 合围栏面与任一保护区面重合 ≥85%（按
                # 小者面积）即判同界，不进绘制层。
                try:
                    _fp = Polygon(coords)
                    _same = _fp.is_valid and any(
                        _fp.intersection(_rp0).area
                        >= 0.85 * min(_fp.area, _rp0.area)
                        for _rp0 in reserve_polys)
                except Exception:
                    _same = False
                if _same:
                    reserve_fence_dropped += 1
                    continue
            barriers.append((tags.get("barrier"), coords))
            continue
        if not tags and len(coords) >= 4 and \
                math.dist(coords[0], coords[-1]) <= 15.0:
            # 无标签闭合/近闭合环（v6.39 §三）：全量抓取后
            # 才可见（Camosun 跑道双环即此类）。不在此处定
            # 性——尾部与关系面/建筑去重后做几何识别。
            bare_rings.append(coords)
    # 多边形关系：大湖、河面、整片林地/公园在 OSM 里常以 multipolygon 关系存储，
    # 只读 way 会整片漏掉（例如 Deer Lake 湖面）
    for rel in relations:
        if "building" in rel.get("tags", {}):
            # 建筑也可以是 multipolygon 关系（带庭院/洞的综合体）
            poly = _relation_polygon(rel, proj)
            if poly is not None:
                _rt = rel.get("tags", {})
                if _rt.get("man_made") == "storage_tank" \
                        or _rt.get("building") == "storage_tank":
                    _add_area("storage_tank", poly, _rt)
                elif _rt.get("building") == "roof":
                    _add_area("roof", poly, _rt)
                else:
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
                golf_course_polys.append((poly, rel.get("tags", {})))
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
    # 跑道环带 + 无标签环识别（v6.39 §三）
    track_annuli = 0
    unidentified_rings = []
    try:
        # 开放 track 线（非环）→ 道路（highway=track 同口径）
        for _tc in track_lines:
            _gap = math.dist(_tc[0], _tc[-1]) if len(_tc) >= 2 else 999.0
            if len(_tc) >= 4 and _gap <= 15.0:
                _ring = _tc if _gap == 0.0 else _tc + [_tc[0]]
                _ann = _track_annulus(_ring)
                if _ann is not None:
                    _add_area("track", _ann)
                    track_annuli += 1
                    continue
            roads.append(("track", _tc))
            road_meta.append({
                "highway": "track", "weak": False,
                "surface": None, "width": None,
                "trail_visibility": None, "access": None,
                "tracktype": None, "sac_scale": None,
                "disused": None, "abandoned": None,
                "bridge": None, "name": None})
            path_lines.append(_tc)
        # 无标签环：先剔除与既有面/建筑几乎重合者（多边形
        # 关系的成员 way 在全量抓取下会以无标签环再出现一
        # 次，不能重复识别），再做同心双环配对。
        _kept_rings = []
        for _bc in bare_rings:
            _bp = _ring_polygon(_bc)
            if _bp is None or _bp.area < 20.0:
                continue
            _dup = False
            for _k2, _p2 in areas:
                _subs2 = list(_p2.geoms) \
                    if isinstance(_p2, MultiPolygon) else [_p2]
                for _q2 in _subs2:
                    if _q2.is_valid and not _q2.is_empty and \
                            abs(_q2.area - _bp.area) <= 0.05 * _bp.area \
                            and _bp.intersection(_q2).area \
                            >= 0.95 * _bp.area:
                        _dup = True
                        break
                if _dup:
                    break
            if not _dup:
                for _b2 in buildings:
                    if abs(_b2.area - _bp.area) <= 0.05 * _bp.area \
                            and _bp.intersection(_b2).area \
                            >= 0.95 * _bp.area:
                        _dup = True
                        break
            if not _dup:
                _kept_rings.append((_bc, _bp))
        _used = [False] * len(_kept_rings)
        for _i, (_bc, _bp) in enumerate(_kept_rings):
            if _used[_i]:
                continue
            _partner = None
            for _j, (_bc2, _bp2) in enumerate(_kept_rings):
                if _j == _i or _used[_j]:
                    continue
                _small, _big = (_bp, _bp2) if _bp.area <= _bp2.area \
                    else (_bp2, _bp)
                _ratio = _small.area / _big.area
                if not (0.55 <= _ratio <= 0.97):
                    continue
                if _big.intersection(_small).area < 0.95 * _small.area:
                    continue
                if _small.centroid.distance(_big.centroid) \
                        > max(25.0, 0.15 * math.sqrt(_big.area)):
                    continue
                _partner = _j
                break
            if _partner is not None:
                _small, _big = (_bp, _kept_rings[_partner][1]) \
                    if _bp.area <= _kept_rings[_partner][1].area \
                    else (_kept_rings[_partner][1], _bp)
                _ann = _big.difference(_small)
                if _ann.is_valid and not _ann.is_empty:
                    _add_area("track", _ann)
                    track_annuli += 1
                    _used[_i] = _used[_partner] = True
                    continue
            unidentified_rings.append(_bc if _bc[0] == _bc[-1]
                                      else _bc + [_bc[0]])
            _used[_i] = True
    except Exception:
        pass
    # 水面内岛落陆面（v6.39 §二）：岛面从水面填充中挖除，
    # 岛按自身类别落色（判据与挖除见 _island_cut_areas）。
    # 须在沙面段之后：沙滩/沼泽的贴岸处理先行，岛屿挖除只
    # 动完全落在水面内的陆地面。area_meta 与 areas 不再同
    # 步增删（只替换水面几何），平行关系不变。
    areas = _island_cut_areas(areas, 4 * half_w * half_h)
    # 小径与溪流交汇处（经典检查点特征）
    try:
        _wlines = [LineString(w) for w, _i, _c in waters_line
                   if len(w) >= 2]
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
        waters_line = [(seg, i, c) for cs, i, c in waters_line
                       for seg in _clip(cs)]
        barriers = [(k, seg) for k, cs in barriers for seg in _clip(cs)]
        railways = [seg for cs in railways for seg in _clip(cs)]
        powerlines = [seg for cs in powerlines for seg in _clip(cs)]
        aerialways = [seg for cs in aerialways for seg in _clip(cs)]
        cliffs = [seg for cs in cliffs for seg in _clip(cs)]
        bridges = [seg for cs in bridges for seg in _clip(cs)]
    except Exception:
        pass
    # 果岭/发球台判定收尾（v6.28；v6.40 球场类型分流）：
    # 自身带 access=no/private → 禁区（不变）。在容器内则
    # 按球场类型分流：pitch_and_putt（golf:course 标签）或
    # 市政小球场（容器无 access 限制且面积 <15 ha）→ 果岭/
    # 发球台按开阔地画、不判紫、不逐斑（QE Pitch & Putt
    # 实测：way 37393626 容器 7.1 ha、内 32 个果岭/发球台
    # 旧版全判实心紫、成图同区为开阔地——v6.39 全量抓取把
    # 容器抓进来后 v6.28 的前提失效、误判复活）；正规球场
    # （UBC 大学球场型）维持禁区。其余（无容器）→ 开阔地。
    _golf_small = _golf_big = 0
    for _gp, _gt in golf_pending:
        _cont = None
        for _cp, _ct in golf_course_polys:
            if _cp.contains(_gp.representative_point()):
                _cont = (_cp, _ct)
                break
        if _gt.get("access") in ("no", "private"):
            oob.append(_gp)
        elif _cont is not None:
            _cp, _ct = _cont
            _small = _ct.get("golf:course") == "pitch_and_putt" \
                or (_ct.get("access") not in ("no", "private")
                    and _cp.area < 150000.0)
            if _small:
                _golf_small += 1
                _add_area("open", _gp, _gt)
            else:
                _golf_big += 1
                oob.append(_gp)
        else:
            _add_area("open", _gp, _gt)
    if _golf_small:
        print(f"  综合：小球场（pitch-and-putt/市政）果岭发球台 "
              f"{_golf_small} 个按开阔地绘制、不判禁入紫（v6.40）")
    # 广场/球场合并（v6.39 §五）：相接/重叠的同类铺装面
    # （paved）在落图前并成一个面——广场被 OSM 切成多块时
    # 逐块画会在块间留下假缝（QE 山顶、BCCH 前庭）；球场
    # 按 surface 分流后落入 paved/sand/scree 三类，相接的
    # 同类球场面同理由此合并（Central Park 12 片沥青网球
    # 场旧版逐片黄矩形，现并成铺装块，只剩围栏线分隔——
    # 围栏走 barriers 独立层、不受合并影响）。合并只动几
    # 何并集（unary_union 的连通分量），不改类别；间隙不
    # 相接的面不会被并。原面计数记入 area_merge_stats，
    # 由 main 打印。area_meta 与 areas 平行：合并分量取
    # 组内最大面的 meta。
    area_merge_stats = {}
    try:
        for _mk in ("paved", "sand", "scree"):
            _idxs = [i for i, (k, _p) in enumerate(areas)
                     if k == _mk]
            if len(_idxs) < 2:
                continue
            _polys = [areas[i][1] for i in _idxs]
            _uni = unary_union(_polys)
            if _uni is None or _uni.is_empty:
                continue
            _comps = list(_uni.geoms) if hasattr(_uni, "geoms") \
                else [_uni]
            _comps = [c for c in _comps
                      if c.geom_type in ("Polygon", "MultiPolygon")
                      and not c.is_empty]
            if len(_comps) >= len(_polys):
                continue
            _new_areas, _new_meta = [], []
            _used = [False] * len(areas)
            for i in _idxs:
                _used[i] = True
            for i, ((k, p), m) in enumerate(zip(areas, area_meta)):
                if not _used[i]:
                    _new_areas.append((k, p))
                    _new_meta.append(m)
            for _c in _comps:
                _best_i, _best_a = None, -1.0
                for _j, _p in enumerate(_polys):
                    try:
                        _ov = _p.intersection(_c).area
                    except Exception:
                        _ov = 0.0
                    if _ov > _best_a:
                        _best_a, _best_i = _ov, _j
                _new_areas.append((_mk, _c))
                _new_meta.append(
                    area_meta[_idxs[_best_i]]
                    if _best_i is not None else None)
            areas, area_meta = _new_areas, _new_meta
            area_merge_stats[_mk] = (len(_polys), len(_comps))
    except Exception:
        area_merge_stats = {}
    # 独立树抽稀（v6.28；v6.36 改参照价值口径）：OSM 的
    # natural=tree 逐棵入库，公园里成百上千（Trout Lake
    # 实测 724 棵），逐棵画圈满图噪声。旧法一律按 8 m 间距
    # 贪心——孤立显著树也可能被邻近杂树挤掉，而参照价值恰
    # 在孤立（Lijian 2026-11-16 判据：留舍看参照物特征是
    # 否明显）。新法：25 m 内无同类的孤立树无条件保留；其
    # 余仍按 8 m 最小间距贪心（成行行道树保留行列印象，
    # 密簇只留疏格，最终选画与点屏在主程序端完成）。
    if points:
        _tree_pts = [(_px, _py) for _px, _py, _pk in points
                     if _pk == "tree"]
        _iso_grid = {}
        for _tx, _ty in _tree_pts:
            _iso_grid.setdefault(
                (int(_tx // 25), int(_ty // 25)), []).append((_tx, _ty))

        def _isolated(_tx, _ty):
            _c = (int(_tx // 25), int(_ty // 25))
            for _di in (-1, 0, 1):
                for _dj in (-1, 0, 1):
                    for _qx, _qy in _iso_grid.get(
                            (_c[0] + _di, _c[1] + _dj), ()):
                        if (_qx, _qy) != (_tx, _ty) and \
                                (_tx - _qx) ** 2 + (_ty - _qy) ** 2 < 625:
                            return False
            return True

        _kept, _cells = [], {}
        for _px, _py, _pk in points:
            if _pk != "tree":
                _kept.append((_px, _py, _pk))
                continue
            if _isolated(_px, _py):
                _kept.append((_px, _py, _pk))
                _cells.setdefault(
                    (int(_px // 8), int(_py // 8)), []).append((_px, _py))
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
            else:
                # v6.40（撒点废止令，Lijian 2026-11-17）：
                # 疏化掉的成簇树不再消失——降为 tree_dot
                # 真位置点（渲染端按 417 小圈/点画在原位），
                # 密度即真实分布；不再有任何规则网格撒点。
                _kept.append((_px, _py, "tree_dot"))
        points = _kept
    if reserve_fence_dropped:
        print(f"  保护区边界围栏环省略（修复批3 显著性）："
              f"{reserve_fence_dropped} 环")
    # 主体公园边界（r109）：park 源面并集的连通分量中，
    # 含帧心者为主体（锚帧以公园为心）；无含心分量取
    # 最大分量。相邻源面以 2 m 缓冲判连通（OSM 公园常
    # 由多 way/relation 拼合、边缘互蹭）。主体之外的小
    # 公园（邻里绿地）不入——点屏语境门据此把帧外住宅/
    # 街道语境与公园主体分开（r108 残差③正解路径）。
    park_body = None
    park_neighbours = None
    if park_body_src:
        try:
            from shapely.geometry import \
                Point as _Pt_pb
            from shapely.ops import \
                unary_union as _uu_pb
            _pbu = _uu_pb(park_body_src)
            _pb_buf = _pbu.buffer(2.0)
            _parts = list(_pb_buf.geoms) \
                if hasattr(_pb_buf, "geoms") else [_pb_buf]
            _ctr = _Pt_pb(0.0, 0.0)
            _pick = None
            for _pp in _parts:
                if _pp.contains(_ctr):
                    _pick = _pp
                    break
            if _pick is None and _parts:
                _pick = max(_parts, key=lambda g: g.area)
            if _pick is not None:
                park_body = _pbu.intersection(
                    _pick.buffer(1.0))
                if park_body is not None \
                        and park_body.is_empty:
                    park_body = None
                # 邻园留存（r110）：主体之外的公园分
                # 量（邻接公园/花园，QE 实证 Riley/
                # Hillcrest/Nat Bailey 等）是公园性绿
                # 地、非住宅街区——点屏语境门须分开对
                # 待（r109 残差⑪），故与主体分开留存。
                _nbr_ps = [_pp for _pp in _parts
                           if _pp is not _pick
                           and _pp.area >= 1000.0]
                if _nbr_ps:
                    _nbr_u = _pbu.intersection(
                        _uu_pb([_pp.buffer(1.0)
                                for _pp in _nbr_ps]))
                    if _nbr_u is not None \
                            and not _nbr_u.is_empty:
                        park_neighbours = _nbr_u
        except Exception:
            park_body = None
    # 高尔夫球场域留存（r110）：球场范围面（organize
    # 只作果岭判定容器、不着色）是独立用地语境——精
    # 养草坪与公园疏林地点屏待遇不同（见 texture 点
    # 屏语境门），留存供语境门使用。
    golf_u = None
    try:
        if golf_course_polys:
            from shapely.ops import unary_union as _uu_gf
            golf_u = _uu_gf([_gp for _gp, _gt
                             in golf_course_polys])
            if golf_u is not None and golf_u.is_empty:
                golf_u = None
    except Exception:
        golf_u = None
    # 治理 G1：出口打稳定 ID＋指纹并校验平行契约（首次交接）。
    # 破坏性自检（验收用）：ORIMAP_GOV_SABOTAGE=swap_meta /
    # drop_meta 在打标后人为错位/删一条，校验必须在此定位。
    _gov.stamp_pairs(areas, area_meta, prefix="org")
    _sab = _gov.sabotage_mode()
    if _sab == "swap_meta":
        _di = [i for i, m in enumerate(area_meta)
               if isinstance(m, dict)][:2]
        if len(_di) == 2:
            area_meta[_di[0]], area_meta[_di[1]] = \
                area_meta[_di[1]], area_meta[_di[0]]
            print(f"  [治理自检] 已人为交换 area_meta[{_di[0]}]"
                  f"/[{_di[1]}] 两条证据元数据（swap_meta）")
    elif _sab == "drop_meta" and area_meta:
        area_meta.pop()
        print("  [治理自检] 已人为删除 area_meta 末条（drop_meta）")
    _gov.validate_pairs(areas, area_meta, "organise 出口")
    return OrgResult((areas, buildings, roads, waters_line,
            barriers, feature_pts,
            points, railways, powerlines, cliffs, bridges, peaks,
            oob, aerialways,
            {"area_meta": area_meta, "road_meta": road_meta,
             "parking_polys": parking_polys,
             "parking_dividers": parking_dividers,
             "park_body": park_body,
             "park_neighbours": park_neighbours,
             "golf_u": golf_u,
             "suspect_areas": suspect_areas, "labels": labels,
             "unidentified_rings": unidentified_rings,
             "track_annuli": track_annuli,
             "parking_omitted": parking_omitted,
             "drinking_water_omitted": drinking_water_n,
             "area_merge_stats": area_merge_stats}))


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


def _chaikin_capped(coords, max_drift_m=0.5, iters=2):
    """漂移受限平滑（v6.39 §四）：Chaikin 切角在稀疏节点弯路
    上实测漂移达 9.81–10.75 m（BCCH/Trout Lake），路形失真。
    本函数先做常规 _chaikin，再逐点量测到**原折线**的距离
    （坐标为投影地面米，见 Projector），超 max_drift_m 的点
    沿「该点→原线最近点」方向按比例拉回至恰达上限——拉回
    后每点漂移 ≤ 上限由构造保证。端点漂移恒 0、不动。计
    算失败回退原线（不平滑也不失真）。仅用于道路绘制调用
    点；面环（_chaikin_ring）与等高线平滑不走这里。"""
    orig = [tuple(p) for p in coords]
    if len(orig) < 3:
        return orig
    try:
        sm = _chaikin(orig, iters)
        segs = [(a, b) for a, b in zip(orig, orig[1:])
                if math.dist(a, b) > 0]
        if not segs:
            return orig
        out = []
        for px, py in sm:
            best_d, best_q = None, None
            for (ax_, ay_), (bx_, by_) in segs:
                vx, vy = bx_ - ax_, by_ - ay_
                L2 = vx * vx + vy * vy
                t = 0.0 if L2 == 0 else max(
                    0.0, min(1.0, ((px - ax_) * vx + (py - ay_) * vy) / L2))
                qx, qy = ax_ + t * vx, ay_ + t * vy
                d = math.hypot(px - qx, py - qy)
                if best_d is None or d < best_d:
                    best_d, best_q = d, (qx, qy)
            if best_d is not None and best_d > max_drift_m:
                r = max_drift_m / best_d
                out.append((best_q[0] + (px - best_q[0]) * r,
                            best_q[1] + (py - best_q[1]) * r))
            else:
                out.append((px, py))
        return out
    except Exception:
        return orig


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



def _draw_cliff(ax, coords, mm, main_lw=1.0, teeth_lw=0.34,
                teeth_step=0.5, teeth_len=0.6, color="black"):
    """悬崖一条线：黑线 + 下坡侧（行进方向右侧）齿线。

    v6.34（审计 R40）：齿距/齿宽/主线宽由调用方按 ISOM/
    ISSprOM 201 规范纸面值折算传入（main_lw/teeth_lw 为磅，
    teeth_step/teeth_len 为纸面 mm，已含比例尺因子 sf）：
    ISOM 主线 0.35 mm、齿 0.12 mm @0.5 mm CC；ISSprOM 主线
    0.50 mm、齿 0.18 mm @0.75 mm CC。旧版齿距恒 3.5 mm，
    为规范的 5–7 倍，崖面读作稀梳。v6.39：齿长由 1.1 mm
    收到规范下限 0.6 mm——主线/齿宽/齿距此前已是规范值，
    唯齿长近下限两倍，QE 采石场崖线呈「黑毛毛虫」（成图
    为细线疏齿、克制）；0.6 mm 与既有规范常量同量级。
    v6.36：加 color 参数——土坎（ISOM 104）同构但用棕
    色，调用方定向后复用本函数（齿恒在行进方向右侧 =
    下坡侧）。"""
    if len(coords) < 2:
        return
    xs, ys = zip(*coords)
    ax.plot(xs, ys, color=color, lw=main_lw, zorder=5,
            solid_capstyle="round")
    acc, nxt = 0.0, teeth_step * mm
    for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
        seg = math.dist((x1, y1), (x2, y2))
        if seg == 0:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        d = nxt - acc
        while d < seg:
            cx_, cy_ = x1 + ux * d, y1 + uy * d
            ax.plot([cx_, cx_ + uy * teeth_len * mm],
                    [cy_, cy_ - ux * teeth_len * mm],
                    color=color, lw=teeth_lw, zorder=5)
            d += teeth_step * mm
        nxt = acc + d   # 相位必须随段推进，否则 d 变负、齿线反向喷满图面
        acc += seg


def _draw_steps(ax, coords, mm, width_m, edge_lw, rung_lw):
    """台阶 ISSprOM 532（v6.36，S1）：双边线 + 横杠、真实宽度成带。

    旧画法 (1.6, 1.6) 粗虚线在图面呈黑色斜叉一片（UBC 红圈
    实测），不是任何标准符号，废除。宽度：OSM width 标签
    （主程序经 road_widths 传入）优先，无标签默认 2.5 m；
    纸面窄于 0.5 mm 时按 0.5 mm 兜底（最小可读宽）。横杠
    间距约 0.5 mm 纸面（踏步示意，非逐级实测）。
    """
    if len(coords) < 2:
        return
    try:
        ls = LineString(coords)
        if ls.length < 0.5:
            return
        w = max(width_m or 2.5, 0.5 * mm)
        half = w / 2.0
        for _side in (1, -1):
            _off = ls.offset_curve(_side * half)
            _geoms = list(_off.geoms) if hasattr(_off, "geoms") \
                else [_off]
            for _g in _geoms:
                if len(_g.coords) >= 2:
                    ox, oy = zip(*_g.coords)
                    ax.plot(ox, oy, color="black", lw=edge_lw,
                            zorder=5, solid_capstyle="round")
        _step = 0.5 * mm
        _d = _step * 0.5
        while _d < ls.length:
            _p = ls.interpolate(_d)
            _p2 = ls.interpolate(min(_d + 0.01, ls.length))
            _ux, _uy = _p2.x - _p.x, _p2.y - _p.y
            _n = math.hypot(_ux, _uy)
            if _n > 0:
                _nx, _ny = -_uy / _n, _ux / _n
                ax.plot([_p.x - _nx * half, _p.x + _nx * half],
                        [_p.y - _ny * half, _p.y + _ny * half],
                        color="black", lw=rung_lw, zorder=5)
            _d += _step
    except Exception:
        # 几何异常回退：至少画一条中心实线，不让台阶无声消失
        xs, ys = zip(*coords)
        ax.plot(xs, ys, color="black", lw=edge_lw, zorder=5)


def _hscreen_segments(poly, spacing_g):
    """水平线网屏（ISOM 407/409：横线纹、朝北向）的线段表。

    在 poly 包围盒内按 spacing_g（地面米）生成等距水平线，
    逐线与多边形求交裁切，返回可绘线段（坐标列表）。线距
    由调用方按规范纸面 CC 值 × sf × mm 折算——matplotlib
    原生 hatch 给不出精确 mm 线距，故不用 hatch。"""
    from shapely.geometry import LineString as _LSeg
    minx, miny, maxx, maxy = poly.bounds
    segs = []
    y = math.floor(miny / spacing_g) * spacing_g
    while y <= maxy:
        try:
            inter = _LSeg([(minx - 1.0, y), (maxx + 1.0, y)]).intersection(poly)
        except Exception:
            inter = None
        if inter is not None and not inter.is_empty:
            parts = list(inter.geoms) if hasattr(inter, "geoms") else [inter]
            for g in parts:
                if g.geom_type == "LineString" and len(g.coords) >= 2:
                    segs.append(list(g.coords))
        y += spacing_g
    return segs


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


def _fill_patch(p, facecolor, zorder, edgecolor="none", lw=0.0,
                hatch=None, alpha=None):
    """面填充 patch：带孔多边形走复合路径保孔（外环 CCW＋
    内环 CW、非零环绕，与水面/跑道环带、禁区同范式）；
    无孔时退化为普通外环填充，行为与旧版一致。

    v6.41（渲染/指派一致性审计定位）：只按外环实心填充
    会丢弃孔洞——栅格面化的主导等级面（外环包全框、带
    上百孔的「矩阵面」）一画，孔内先画的异级斑块整片被
    洗成矩阵色（McCartney 实测 405→406 盖印 44 ha）。
    一切实心/纹理填充统一走本函数，孔内底图自然露底。"""
    kw = dict(facecolor=facecolor, edgecolor=edgecolor,
              zorder=zorder)
    if lw:
        kw["lw"] = lw
    if hatch:
        kw["hatch"] = hatch
    if alpha is not None:
        kw["alpha"] = alpha
    if len(p.interiors) == 0:
        return MplPolygon(np.asarray(p.exterior.coords),
                          closed=True, **kw)
    from matplotlib.path import Path as _MplPathF
    from matplotlib.patches import PathPatch as _PathPatchF
    from shapely.ops import orient as _orientF
    _op = _orientF(p, sign=1.0)
    _verts, _codes = [], []
    for _ring in [_op.exterior, *_op.interiors]:
        _rc = list(_ring.coords)
        if len(_rc) < 3:
            continue
        _verts.extend(_rc)
        _codes.extend([_MplPathF.MOVETO]
                      + [_MplPathF.LINETO] * (len(_rc) - 2)
                      + [_MplPathF.CLOSEPOLY])
    return _PathPatchF(_MplPathF(_verts, _codes), **kw)


def draw_map(out_base, title, subtitle, proj, half_w, half_h, scale,
             areas, buildings, roads, waters_line, barriers,
             elev, interval, course, codes, total_len, climb, points, style,
             c_marks=None, side_marks=None, railways=(), powerlines=(),
             cliffs=(), bridges=(), peaks=(), elev_source="srtm",
             canopy=(), oob=(), aerialways=(),
             mode="normal", score_total=None, time_limit=None,
             decl_deg=0.0, north_color="#009EE0", north_lw=0.34,
             north_spacing=None, contour_pack=None, road_levels=None,
             labels=(), road_widths=None, banks=(), road_plans=None,
             landforms=(), unidentified_rings=(), forbidden_roads=(),
             platform_edges=(), body_only=False):
    has_course = course is not None
    start, controls, finish = course if has_course else (None, [], None)
    pal = PALETTES[style]
    mm = scale / 1000.0                    # 图上 1mm 对应的地面米数
    # ---- v6.34 符号尺寸比例尺机制（审计 R57，系统性总根源）----
    # ISOM 尺寸定于 1:15000、ISSprOM 定于 1:4000（各符号的
    # 「基准尺寸」）；放大比例尺时符号须等比放大（ISOM
    # §2.9.1：1:10000 放大 150%），小于基准比例尺时不缩小
    # （可读性下限，与路线符号 enl 的地面恒定口径有别：
    # 地图符号以纸面可读为准）。旧版全部符号为纸面恒定磅值，
    # 1:10000 林地图与短距离图的等高线等系统性偏细约 1/3。
    # sf 作用于纸面定义的符号：等高线 101/102/103、水系线
    # 304/305/306、悬崖 201、石块 204、高程点 603、植被
    # 网屏 402/407/409 的线距与线宽。地面真宽类（道路
    # 502/503，审计 R29）不走此机制，另行处理。
    _REF_SCALE = 4000 if style == "sprint" else 15000
    sf = max(1.0, _REF_SCALE / scale)
    MMPT = 2.83465                         # 1 mm = 2.83465 pt

    def _lw(mm_paper):
        """基准比例尺纸面 mm → 本图线宽磅值。"""
        return mm_paper * sf * MMPT
    # 等高线基准尺寸（mm @基准比例尺）与 103 虚线型式
    if style == "sprint":
        _c101, _c102, _c103 = 0.21, 0.30, 0.15
        _c103_dash = (3.0, 0.3)            # ISSprOM 103
    else:
        _c101, _c102, _c103 = 0.14, 0.25, 0.10
        _c103_dash = (2.0, 0.2)            # ISOM 103
    # 幅面由「范围 × 比例尺」推导（v6.9 用户规则：选定范围整片按
    # 选定比例尺出图，不缩范围、不改比例尺，纸张随之变大；
    # 边距与侧栏宽保持 A4 版式数值，范围恰为 A4 时与旧版完全一致）
    map_w_mm = 2 * half_w * 1000.0 / scale
    map_h_mm = 2 * half_h * 1000.0 / scale
    # v6.40 版式（Lijian 2026-11-17 评审）：地图主体优先——
    # 取消整高右侧栏（70 mm × 全高，信息块只占顶部约 22 mm、
    # 其余全是空白），家具压成顶部紧凑信息带（17 mm）＋底
    # 部页脚一行；图纸按地图幅面＋紧凑边距排版（左 8 /
    # 右 6 / 底 10 / 顶 5 mm），消除大面积上下留白。图纸尺
    # 寸随幅面走，真实比例尺不变（不许为填页改比例尺）。
    # 只出图体模式（编辑器链路，v6.41+）：编辑器第一站生成的
    # 底图只作稿纸底衬，标题/比例尺条/页脚由编辑器稿纸统一
    # 出一套——图体模式下图纸恰等于地图幅面、无任何家具
    # （顶部信息带、图内比例尺条、页脚文字全省），磁北线与
    # 指北标属图体保留。独立版默认关、行为不变。
    if body_only:
        fig_w_mm = map_w_mm
        fig_h_mm = map_h_mm
    else:
        fig_w_mm = 8 + map_w_mm + 6
        fig_h_mm = 10 + map_h_mm + 17 + 5
    _pf = _paper_fit(fig_w_mm, fig_h_mm)
    print(f"  图纸：{fig_w_mm:.0f}×{fig_h_mm:.0f} mm"
          f"（最小标准纸 {_pf[0]}{_pf[1]}向；图纸随图幅、"
          "比例尺不变）")
    # v6.36：出图 DPI 300 → 600（用户队列）——细线（505/532/
    # 点屏）在 300 dpi 下发虚，600 与印刷端一致。
    fig = plt.figure(figsize=(fig_w_mm / 25.4, fig_h_mm / 25.4), dpi=600)
    if body_only:
        ax = fig.add_axes([0, 0, 1, 1])
    else:
        ax = fig.add_axes([8 / fig_w_mm, 10 / fig_h_mm,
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
    _sea_fill = _sea_fill_map(
        areas, 4 * half_w * half_h,
        frame_poly=Polygon([(-half_w, -half_h), (half_w, -half_h),
                            (half_w, half_h), (-half_w, half_h)]))
    # v6.52 临摹修复（QE 采石池实证）：沼泽面不得压盖开阔
    # 水面——OSM 湿地多边形常把池塘一并圈入，marsh 填充与
    # 横纹按原面绘制会横切水面（成图口径：水面完整、沼泽
    # 只在岸外）。绘制前把 marsh 面对水面并集作差。
    if _water_union is not None:
        _areas_fixed = []
        for _k, _p in areas:
            if _k == "marsh":
                try:
                    _p = _p.difference(_water_union)
                    if not _p.is_valid:
                        _p = _p.buffer(0)
                except Exception:
                    pass
                if hasattr(_p, "geoms"):
                    _p = MultiPolygon(
                        [q for q in _p.geoms
                         if q.geom_type == "Polygon"])
                if _p.is_empty:
                    continue
            _areas_fixed.append((_k, _p))
        areas = _areas_fixed
    # 冠层植被背景层（HRDEM DSM−DTM 推算的林相分级）：只作底子，
    # OSM 已测绘的植被/土地面画在它上面、以 OSM 为准。
    # v6.41：填充走 _fill_patch 复合路径保孔——带孔的矩阵面
    # 不再把孔内先画的异级冠层面整片盖印（审计定位）。
    # 先按水面裁切：冠层是栅格块拼面，不裁会在海岸线/湖岸以
    # 方块切进水里（UBC 对照图实测，v6.17）；陆侧边缘仍保留
    # v6.13 的平滑轮廓，裁口沿岸线走。
    # 路面并集（r117 南坡扶手则，Finch×ChatGPT 2026-11-22
    # 收敛）：407/409 条纹只许在已观测、同层的路面内部裁
    # 断——路面几何＝铺装面 ∪ 路计划段按其地面宽缓冲（带
    # 路取 width_m 半宽、线符号路下限 0.7 m＝0.35 mm 线宽
    # 的地面半宽），不向路外扩净空圈；条纹表达减速，路外
    # 留白会伪造开口。面填充不动，只裁条纹段。
    _road_surf_u = None
    try:
        from shapely.geometry import LineString as _LS_rs
        from shapely.ops import unary_union as _uu_rs
        _rs = [p for k, p in areas
               if k == "paved" and p is not None
               and not p.is_empty]
        for _pl in (road_plans or []):
            _bw = float(_pl.get("width_m") or 3.0)
            _half = max(_bw / 2.0, 0.7)
            for _pc in _pl.get("pieces") or []:
                if len(_pc) >= 2:
                    _rs.append(_LS_rs(_pc).buffer(_half))
        if _rs:
            _road_surf_u = _uu_rs(_rs)
    except Exception:
        _road_surf_u = None
    if _road_surf_u is None:
        print("  渲染：⚠ 条纹路面裁断未启用（路面几何构造"
              "失败），407/409 条纹按未裁口径绘制")
    for kind, poly in canopy:
        if _water_union is not None:
            try:
                poly = poly.difference(_water_union)
                if not poly.is_valid:
                    poly = poly.buffer(0)
            except Exception:
                pass
        # difference 可产出 GeometryCollection（多边形＋线
        # 残段），只取多边形部件（KEW 实测崩溃教训）
        if hasattr(poly, "geoms"):
            polys = [q for q in poly.geoms
                     if q.geom_type == "Polygon"]
        else:
            polys = [poly]
        for p in polys:
            if p.is_valid and not p.is_empty:
                ax.add_patch(_fill_patch(p, pal[kind], 0.5))
                if kind in ("under_slow", "under_fight"):
                    # 灌木层符号（ISOM 407/409）：底色上加绿色
                    # **横线**纹（朝北向）。v6.34（审计 R13/
                    # R14）：旧版为竖纹 hatch、方向反了且线距
                    # 不受控；规范 407 线 0.12 mm @0.84 mm CC、
                    # 409 线 0.14 mm @0.42 mm CC（409 底色为
                    # 406 浅绿，即调色板 under_fight）。线段按
                    # 规范线距实算裁切（_hscreen_segments）。
                    from matplotlib.collections import \
                        LineCollection as _LC
                    _scr_cc, _scr_lw = (0.84, 0.12) \
                        if kind == "under_slow" else (0.42, 0.14)
                    # 条纹段在路面内部裁断（r117，见上方
                    # _road_surf_u 构造注）：填充面 p 不
                    # 动，只对线段生成面扣路面。
                    _sp = p
                    if _road_surf_u is not None:
                        try:
                            _pd = p.difference(_road_surf_u)
                            if not _pd.is_valid:
                                _pd = _pd.buffer(0)
                            if not _pd.is_empty:
                                _sp = _pd
                        except Exception:
                            _sp = p
                    _segs = []
                    _sparts = list(_sp.geoms) \
                        if hasattr(_sp, "geoms") else [_sp]
                    for _q in _sparts:
                        if _q.geom_type == "Polygon" \
                                and not _q.is_empty:
                            _segs.extend(_hscreen_segments(
                                _q, _scr_cc * sf * mm))
                    # 线网绿随 410 色（r106 成图实测色板转正）
                    _scr_green = "#12AA22"
                    if _segs:
                        ax.add_collection(_LC(
                            _segs, colors=_scr_green,
                            linewidths=_lw(_scr_lw), zorder=0.55))
                    for _ring in [p.exterior, *p.interiors]:
                        ax.add_patch(MplPolygon(
                            np.asarray(_ring.coords), closed=True,
                            facecolor="none", edgecolor=_scr_green,
                            lw=0.6, alpha=0.65, zorder=0.55))

    # 土地覆盖（大块先画）。未标密度的 OSM 林地（405 白）先画到冠层
    # 层之下：这类面只说明"有林"，疏密以冠层分级为准，否则整片白会
    # 把冠层绿全盖掉（BC 山区的大 wood 关系面实测达数十 km²）；其余
    # 土地覆盖照旧画在冠层之上、以 OSM 测绘为准。v6.36：campus
    # （校园/机构容器用地）同入下层——它只是底色背景，面内的
    # 冠层、公园、球场等一律以各自图层为准（漏林修复）。
    for _under in (True, False):
        for kind, poly in sorted(areas, key=lambda a: -a[1].area):
            if (kind in ("forest", "campus")) != _under:
                continue
            polys = list(poly.geoms) if isinstance(poly, MultiPolygon) \
                else [poly]
            for p in polys:
                if p.is_valid and not p.is_empty:
                    _draw = _sea_fill.get(id(p), [p]) \
                        if kind == "water" else [p]
                    for _rp in _draw:
                        if _rp.is_valid and not _rp.is_empty:
                            if kind == "paved" \
                                    and _rp.area >= 800.0:
                                # 铺装面轮廓平滑（v6.54 临摹
                                # 三轮，Lijian 红线）：v6.53
                                # 只平滑了 DTM 平面，OSM 源沥
                                # 青面（广场北缘）仍是粗折线；
                                # 同口径（抽稀 1.5＋漂移
                                # 上限 3 m＋面积守卫）统一。
                                try:
                                    _sm = _gen._smooth_one_poly(
                                        _rp, 1.5, 3.0)
                                    if _sm is not None \
                                            and _sm.is_valid \
                                            and not _sm.is_empty \
                                            and 0.85 <= \
                                            _sm.area / _rp.area \
                                            <= 1.15:
                                        _rp = _sm
                                except Exception:
                                    pass
                            if kind in ("water", "track") \
                                    and len(_rp.interiors) > 0:
                                # 复合路径填充（v6.39）：水面内
                                # 岛（内环）与跑道环带（内环）必
                                # 须露底——只描外环的 MplPolygon
                                # 会把洞填满（吞岛/跑道内场被盖
                                # 的渲染根）。外环 CCW＋内环 CW
                                # 非零环绕（同禁区画法）。
                                from matplotlib.path import \
                                    Path as _MplPathW
                                from matplotlib.patches import \
                                    PathPatch as _PathPatchW
                                from shapely.ops import \
                                    orient as _orientW
                                _op = _orientW(_rp, sign=1.0)
                                _verts, _codes = [], []
                                for _ring in [_op.exterior,
                                              *_op.interiors]:
                                    _rc = list(_ring.coords)
                                    _verts.extend(_rc)
                                    _codes.extend(
                                        [_MplPathW.MOVETO]
                                        + [_MplPathW.LINETO]
                                        * (len(_rc) - 2)
                                        + [_MplPathW.CLOSEPOLY])
                                ax.add_patch(_PathPatchW(
                                    _MplPathW(_verts, _codes),
                                    facecolor=pal[kind],
                                    edgecolor="none",
                                    zorder=0.4 if _under else 1))
                            elif kind == "construction":
                                # 施工面（v6.39 §五）：紫色斜纹
                                # （参照本图既有 hatch 画法——森
                                # 林式禁区 709 的 PathPatch hatch
                                # 与沼泽 hatch 同族）+ 细紫边，
                                # 无实心填充：底为图面白，斜纹
                                # 色由 edgecolor 承载（matplotlib
                                # hatch 口径），第二块无纹 patch
                                # 只收边线。
                                ax.add_patch(MplPolygon(
                                    np.asarray(_rp.exterior.coords),
                                    closed=True, facecolor="none",
                                    edgecolor=C_COURSE,
                                    lw=_lw(0.12), hatch="///",
                                    zorder=0.4 if _under else 1))
                                ax.add_patch(MplPolygon(
                                    np.asarray(_rp.exterior.coords),
                                    closed=True, facecolor="none",
                                    edgecolor=C_COURSE,
                                    lw=_lw(0.18),
                                    zorder=1.01))
                            elif kind == "garden":
                                # 花园（r121 修正，v6.52 口径
                                # 废止）：只画橄榄绿种植面打底，
                                # 不自动打格网。v6.52「内缩床芯
                                # 紫格网」是误读——QE 采石场花
                                # 园实测：足迹 5,572 m² 内成图紫
                                # 网仅 884 m²（15.9%，中南部一
                                # 簇），而内缩核打格约 3,000+ m²、
                                # 整面铺格；园内芯 ≠ 花坛。紫格
                                # 网只属于有花坛身份的面
                                # （flowerbed / bed_lav，由紫格
                                # 审计按 BEDS 表恢复）；园内路
                                # 由面几何差分露出（见 G4）。
                                ax.add_patch(_fill_patch(
                                    _rp, pal["garden"],
                                    0.4 if _under else 1))
                            elif kind == "flowerbed":
                                # 花坛（v6.44，QE 红圈 R5）：
                                # 成图口径为紫格网禁入面——无
                                # 实心填充，双向斜纹交叉成格
                                # （同 construction 的 hatch 画
                                # 法），黑硬边由链后既有代码
                                # 补画。旧口径实心紫填读作普
                                # 通禁区斑块、坛形丢失。
                                # v6.53：小花坛（<60 m²，广
                                # 场花池级）格网在纸面糊成紫
                                # 斑——成图按种植岛画：橄榄
                                # 底＋黑硬边（边线由链后代码
                                # 补），不打格网。
                                if _rp.area < 60.0:
                                    ax.add_patch(_fill_patch(
                                        _rp, pal["garden"],
                                        0.4 if _under else 1))
                                else:
                                    for _hh in ("///",
                                                chr(92) * 3):
                                        ax.add_patch(MplPolygon(
                                            np.asarray(
                                                _rp.exterior
                                                .coords),
                                            closed=True,
                                            facecolor="none",
                                            edgecolor=pal[
                                                "flowerbed"],
                                            lw=_lw(0.12),
                                            hatch=_hh,
                                            zorder=0.4 if _under
                                            else 1))
                            elif kind == "bed_lav":
                                # 浅紫底紫格床（r107 紫格补画
                                # 专用类）：成图实测底色
                                # (244,208,245) 打底＋紫格网
                                # （格网画法同 flowerbed）。
                                # 底色面与格网同面一次画完，
                                # 不依赖两面绘制顺序。
                                ax.add_patch(_fill_patch(
                                    _rp, pal["bed_lav"],
                                    0.4 if _under else 1,
                                    edgecolor="#000000",
                                    lw=_lw(0.14)))
                                for _hh in ("///",
                                            chr(92) * 3):
                                    ax.add_patch(MplPolygon(
                                        np.asarray(
                                            _rp.exterior
                                            .coords),
                                        closed=True,
                                        facecolor="none",
                                        edgecolor=pal[
                                            "flowerbed"],
                                        lw=_lw(0.12),
                                        hatch=_hh,
                                        zorder=0.4 if _under
                                        else 1))
                            elif kind == "storage_tank":
                                # 储罐（v6.39 §八）：灰色轮廓，
                                # 不填黑圆盘、不填色。
                                ax.add_patch(MplPolygon(
                                    np.asarray(_rp.exterior.coords),
                                    closed=True, facecolor="none",
                                    edgecolor="#808080",
                                    lw=_lw(0.18),
                                    zorder=0.4 if _under else 1))
                            elif kind == "roof":
                                # 屋顶/凉棚（v6.39 §八）：浅灰
                                # 面 + 灰轮廓，不作建筑深色。
                                # v6.52 临摹修正：sprint 图面不
                                # 绘——凉棚只是柱上盖顶、地面仍
                                # 是广场，成图（GVOC QE）整类
                                # 省略，浅灰条压在铺装面上只
                                # 剩杂物感；forest 口径不变。
                                if style != "sprint":
                                    ax.add_patch(MplPolygon(
                                        np.asarray(
                                            _rp.exterior.coords),
                                        closed=True,
                                        facecolor=pal[kind],
                                        edgecolor="#808080",
                                        lw=_lw(0.1),
                                        zorder=0.4 if _under
                                        else 1))
                            else:
                                # v6.41：默认实心填充同走复合
                                # 路径保孔（areas 侧植被面带孔
                                # 时的潜伏同类盖印一并消除；
                                # 水面/跑道分支已有保孔范式，
                                # 不动）。
                                ax.add_patch(_fill_patch(
                                    _rp, pal[kind],
                                    0.4 if _under else 1))
                            if kind == "residential" and style == "sprint":
                                # 禁入面收口（v6.33）：与 sprint 禁区
                                # 同系的细紫边，压在填充之上、道路
                                # 描边之下。
                                ax.add_patch(MplPolygon(
                                    np.asarray(_rp.exterior.coords),
                                    closed=True, facecolor="none",
                                    edgecolor=C_COURSE, lw=0.6,
                                    zorder=1.01))
                            if kind == "flowerbed":
                                # 花坛硬边（v6.36，E1）：禁入紫
                                # 填充之上描黑细边成线——花坛是
                                # 硬质边界地物，无边则读作普通
                                # 紫区斑块。
                                ax.add_patch(MplPolygon(
                                    np.asarray(_rp.exterior.coords),
                                    closed=True, facecolor="none",
                                    edgecolor="black",
                                    lw=_lw(0.1), zorder=1.01))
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
            if kind == "track":
                # 跑道环带（v6.39 §三）：内外黑边线收口（外环
                # 在此描，内环逐个描），带面填充在面层已按复
                # 合路径露底内场。不走 Chaikin 环平滑：环带宽
                # 度即数据，不再二次变形。
                _trx, _try = zip(*list(p.exterior.coords))
                ax.plot(_trx, _try, color="black", lw=0.7, zorder=2,
                        solid_capstyle="round")
                for _iring in p.interiors:
                    _irx, _iry = zip(*list(_iring.coords))
                    ax.plot(_irx, _iry, color="black", lw=0.7,
                            zorder=2, solid_capstyle="round")
            elif kind == "marsh":
                ax.plot(rx, ry, color=pal["water"], lw=0.6, alpha=0.55,
                        zorder=2, linestyle=(0, (0.4, 1.8)),
                        solid_capstyle="round")
            elif kind in ("forest", "veg_slow", "veg_walk", "veg_fight",
                          "open", "park", "sand", "orchard"):
                # 416 植被界点线一律不画（Lijian 2026-11-22
                # 20:26 定案：「这些一律去掉」——逐面描边、
                # 林分并集外轮廓、内环全都不留；植被边界只
                # 由色块本身的边缘表达。r121 初版的并集轮
                # 廓方案亦按此裁定删除）。204 石块黑圆点是
                # 真地物符号，不在此列。
                pass
    # 未识别闭合环（v6.39 §三）：无标签单环无法定性，但不许
    # 静默丢弃——画细灰轮廓留痕，计数在运行日志（organize
    # 识别、main 打印）。地物本体待实勘/后续识别定性。
    for _ur in unidentified_rings or ():
        if len(_ur) >= 2:
            _ux, _uy = zip(*_ur)
            ax.plot(_ux, _uy, color="#555555", lw=0.5, zorder=2,
                    solid_capstyle="round", solid_joinstyle="round")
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
    # 疏林 402（v6.40 撒点废止令，Lijian 2026-11-17 定规）：
    # 旧版在 park/open 面上按 0.75 mm CC 规则网格匀撒绿点
    # （park 面无树证据门槛，QE 框实测 ≈380 点/ha、与真树
    # ≈4.3 棵/ha 差一至两个数量级）——冠层撒点不代表疏密/
    # 通过率，无意义，生成路径关停。402 只留底色；散树一律
    # 按真实位置画（points 的 tree / tree_dot，见点地物段：
    # 数据源 OSM natural=tree 等真实树位，无树位数据处不画
    # 点）。符号本身保留：有真实疏树证据的面由其真位置点
    # 自然成屏，疏密即真实分布。
    # 沼泽纹理（ISOM 307/308：浅蓝底上加蓝色横线纹）
    for kind, poly in areas:
        if kind != "marsh":
            continue
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
        for p in polys:
            if p.is_valid and not p.is_empty:
                ax.add_patch(_fill_patch(
                    p, "none", 2, edgecolor=pal["water"], lw=0.3,
                    hatch="--"))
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
                    _path, facecolor="#A659C0",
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
    # 水系线（v6.34 分级，审计 R23/R24）：304 宽水道
    # 0.30 mm；305 小水道林地 0.18 / 短距离 0.21 mm；306
    # 间歇水道同 305 线宽、虚线型式按规范（ISOM dash
    # 1.25 / gap 0.25 mm；ISSprOM 1.87 / 0.37 mm）。线宽
    # 与虚线均为基准比例尺纸面值 × sf。旧版一律 lw=1.6 pt
    # = 0.56 mm，不分河溪沟。
    _w305 = 0.21 if style == "sprint" else 0.18
    _w306_dash = (1.87, 0.37) if style == "sprint" else (1.25, 0.25)
    # 间歇溪可读性（v6.40，Camosun 复拆 §7）：306 在绿底
    # 上细蓝虚线近乎消失——sprint/公园框线宽 0.21 → 0.25
    # mm、色随 301 纯青（调色板 water 已换 #00FFFF），虚
    # 线语法（dash 型式）不变。
    for coords, _interm, _wcls in waters_line:
        xs, ys = zip(*_chaikin(coords))
        kw = dict(color=pal["water"], zorder=2,
                  solid_capstyle="round")
        if _wcls == "304":
            kw["lw"] = _lw(0.30)
        elif _wcls == "306":
            kw["lw"] = _lw(0.25 if style == "sprint" else _w305)
            # 虚线序值同 103 口径折算（matplotlib 序列乘线宽）；
            # butt 端帽：round 端帽会把 dash 拉长 lw、gap 缩短
            # lw，印出的型式偏离规范值（v6.34 实测修正）
            kw["linestyle"] = (0, (_w306_dash[0] / _w305,
                                   _w306_dash[1] / _w305))
            kw["dash_capstyle"] = "butt"
        else:
            kw["lw"] = _lw(_w305)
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
                    color=C_CONTOUR,
                    lw=_lw(_c102 if _idx else _c101),
                    zorder=3, solid_capstyle="round",
                    solid_joinstyle="round")
        # 辅助等高线（v6.26，ISOM 103）：半距虚线，只在缓
        # 坡整线间距过宽处补形（筛选在综合阶段完成）。
        # v6.34（审计 R6）：线宽与虚线型式按规范——ISOM
        # 0.10 mm、dash 2.0 / gap 0.2 mm；ISSprOM 0.15 mm、
        # dash 3.0 / gap 0.3 mm（× sf）。注意 matplotlib 的
        # 虚线序列会再乘以线宽（磅）：序值须按「目标 mm ÷
        # 线宽 mm」折算（sf 约掉），否则实际 dash 只有名义
        # 值的 lw 倍——旧版 (5,3) @lw0.35 实测 dash 仅
        # 0.68 mm、近点线，根源在此。
        for _coords in contour_pack.get("form_lines") or []:
            ax.plot([p[0] for p in _coords], [p[1] for p in _coords],
                    color=C_CONTOUR, lw=_lw(_c103), zorder=3,
                    linestyle=(0, (_c103_dash[0] / _c103,
                                   _c103_dash[1] / _c103)),
                    dash_capstyle="butt",
                    solid_joinstyle="round")
        # 注记避让（r103，乙组 12；v6.52 欠账）：锚点
        # 7 m 盘压到铺装/水面/建筑/路带者换位，候选全
        # 撞则跳过该注记——旧口径定点压线（80 压路、
        # 110 压床、120 压路缘，同窗实证）。
        _lbl_obs = None
        try:
            from shapely.geometry import \
                LineString as _LS_l, Point as _Pt_l
            from shapely.ops import unary_union as _uu_l
            _obs = [p for k, p in areas
                    if k in ("paved", "water", "residential")
                    and p is not None and not p.is_empty]
            _obs += [b for b in buildings
                     if b is not None and not b.is_empty]
            for _pl in (road_plans or []):
                _bw = float(_pl.get("width_m") or 3.0)
                _buf = 3.0 if _pl.get("as_line") \
                    else _bw / 2.0 + 2.0
                for _pc in _pl.get("pieces") or []:
                    if len(_pc) >= 2:
                        _obs.append(_LS_l(_pc).buffer(_buf))
            if _obs:
                _lbl_obs = _uu_l(_obs)
        except Exception:
            _lbl_obs = None
        for _lv, _coords in _sorted:
            if int(round(_lv / interval)) % 5 != 0:
                continue
            _n = _lbl_done.get(_lv, 0)
            if _n >= 5:
                continue
            _L = _seg_len(_coords)
            if _L < 60:
                continue
            _want = 1 if _L < 350 else 2
            _cands = [0.5, 0.32, 0.68, 0.18, 0.82] \
                if _want == 1 else \
                [0.3, 0.7, 0.5, 0.15, 0.85, 0.42, 0.58]
            _placed = []
            for _f in _cands:
                if len(_placed) >= _want \
                        or _lbl_done.get(_lv, 0) \
                        + len(_placed) >= 5:
                    break
                if any(abs(_f - _g) < 0.25
                       for _g in _placed):
                    continue
                _k = min(len(_coords) - 2,
                         max(1, int(len(_coords) * _f)))
                _x, _y = _coords[_k]
                if _lbl_obs is not None and _Pt_l(
                        _x, _y).buffer(7.0).intersects(
                        _lbl_obs):
                    continue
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
                _placed.append(_f)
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
                        linewidths=[_lw(_c102) if int(round(l / interval)) % 5 == 0
                                    else _lw(_c101)
                                    for l in levels], zorder=3)
        idx_levels = [l for l in levels if int(round(l / interval)) % 5 == 0]
        try:
            ax.clabel(cs, idx_levels, inline=True, fontsize=6, fmt="%d",
                      colors=[C_CONTOUR])
        except Exception:
            pass
    # 道路与小径（先套边后路面）；v6.37：双轴符号 + 绘制
    # 计划（generalisation.build_road_records 定符号，
    # analyse_road_network 定连接语法）——虚线相位（清晰
    # 路口接合 / 不明显路口错开 / 小桥一划居中）与无桥过
    # 溪断点全在综合阶段定案，这里只按计划绘制。两套符
    # 号系统（ISOM / ISSprOM）参数表在 generalisation.
    # ROAD_DASH / ROAD_BAND_EDGE，严格分开、不混用。
    # road_plans 缺失时按 road_levels 旧口径临时组装计划
    # （兼容旧调用，符号为近似回退）。
    import generalisation as _gen_r
    if road_plans is None:
        _sym_fb = {"forest": {1: "503", 2: "504", 3: "505",
                              4: "506", 5: "506", 6: "507"},
                   "sprint": {1: "501", 2: "505", 3: "505",
                              4: "506", 5: "507", 6: "507"}}
        road_plans = []
        for (_hw, _cs), _lv, _wid in zip(
                roads, road_levels or [None] * len(roads),
                road_widths or [None] * len(roads)):
            road_plans.append({
                "symbol": "532" if _hw == "steps"
                          else _sym_fb[style].get(_lv, "505"),
                "pieces": [_cs], "offsets": None,
                "hw": _hw,
                "width_m": _wid})
    _DASH = _gen_r.ROAD_DASH[style]
    _LINEW = _gen_r.ROAD_LINE_W[style]
    _BAND_EDGE = _gen_r.ROAD_BAND_EDGE[style]
    _BAND_MIN = _gen_r.ROAD_BAND_MIN[style]
    # 502 填充 = 50% 棕（ISOM 口径的半调棕）
    _FILL_502 = "#E8A774"

    # 501 带宽下限按路级分档（v6.40，道路专研 R1；纸面
    # mm @1:4000，换算到本图比例尺）：真宽换算常把住宅路/
    # 步道压到 0.6–0.8 mm 细带（QE 环路 4 m 路只剩 0.8 mm、
    # 读感像直路即此），成图主路带 3.0–3.4 mm、步道带
    # ≈1.3 mm。只抬符号带宽、不动几何（形状一致口径）。
    # v6.49 路宽放大则：车行道下限按成图实测 ×1.25（主路
    # 3.5 mm、环路/住宅 2.0 mm @1:4000）；步道带下限维持
    # 1.3 mm（成图实测 1.0–1.3 mm，本轮起步道成带后此下
    # 限才真正生效）。
    _BAND_FLOOR_501 = {"motorway": 3.8, "trunk": 3.8,
                       "primary": 3.5, "secondary": 3.0,
                       "tertiary": 2.5, "residential": 2.0,
                       "unclassified": 2.0, "living_street": 1.9,
                       "service": 1.5, "pedestrian": 1.2,
                       "footway": 0.6, "path": 0.6,
                       "cycleway": 0.8, "track": 1.5}
    # v6.52 临摹复测（2026-11-18 夜，QE 成图扫描线实测，
    # 比例尺杆标定 6.07 px/mm）：花园园路带宽 0.33–0.99
    # mm、典型 0.5 mm，无 1.3 mm 级园路——v6.49 的
    # 1.0–1.3 mm 系广场主带误记为园路（v6.50 已就
    # ROAD_BAND_MIN 更正过同一误测，但本地板表漏改，
    # max() 恒取 1.3，园路带宽从未真正降下来：用户
    # 2026-11-18 22:57「道路特点一点都没体现」的主因
    # 之一）。footway/path 地板改 0.6（与 ROAD_BAND_MIN
    # 同口径），cycleway 0.8，pedestrian 1.2（广场主带
    # 口径保留在 pedestrian/service 上）。

    def _band_geom(plan):
        """成带符号 → (总宽 pt, 填充宽 pt, 填充色)。总宽 =
        地面宽换算纸面，下限为规范最小符号宽度（×sf）。"""
        sym = plan["symbol"]
        _gw = plan.get("width_m") or 3.0
        _tot_mm = max(_gw / mm, _BAND_MIN[sym] * sf)
        if style == "sprint" and sym == "501":
            _fl = _BAND_FLOOR_501.get(plan.get("hw") or "")
            if _fl:
                _tot_mm = max(_tot_mm, _fl * 4000.0 / scale)
        _edge_pt = _lw(_BAND_EDGE[sym])
        _tot_pt = _tot_mm * MMPT
        _fill_pt = max(_tot_pt - 2 * _edge_pt, 0.3 * MMPT)
        if style == "forest":
            _fc = _FILL_502
        elif sym == "501":
            _fc = pal["paved"]
        else:
            _fc = pal["road_fill"]
        return _tot_pt, _fill_pt, _fc

    # ---- 道路接缝处理（临摹三轮，2026-11-19）----
    # ① 路×平面接缝：成带路穿入铺装平面（≥400 m²）时套
    # 边须在平面边界收住、平面内段与平面齐平（成图口
    # 径：路到平面边收边）；现状是套边连同圆头帽整段压
    # 进平面（Seasons 车道尽头帽即此）。只处理真正穿界
    # 的段（面外、面内皆有）——整段在平面内的环路等按
    # 平面吸收则的既有口径不动。线符号路同理在界止线。
    # ② 路×路节点：OSM 按 way 切段、段端圆头帽在节点叠
    # 成黑团；端点与他段共享（含 T 型贴合）时把该端延
    # 伸半带宽埋进邻段并改平头帽，节点成干净汇合。
    _plane_u = None
    try:
        from shapely.ops import unary_union as _uu_shp
        _pl = [_p for _k, _p in areas
               if _k == "paved" and _p.area >= 400.0]
        if _pl:
            _plane_u = _uu_shp(_pl)
    except Exception:
        _plane_u = None
    _end_cnt = {}
    _all_pieces = []
    for _pl2 in road_plans or ():
        for _pc2 in _pl2.get("pieces") or ():
            if len(_pc2) >= 2:
                _all_pieces.append([tuple(_c) for _c in _pc2])
                for _e in (_pc2[0], _pc2[-1]):
                    _k2 = (round(_e[0] * 2), round(_e[1] * 2))
                    _end_cnt[_k2] = _end_cnt.get(_k2, 0) + 1
    _piece_tree = None
    try:
        from shapely import STRtree as _STRt
        from shapely.geometry import LineString as _LSg
        if _all_pieces:
            _piece_tree = (_STRt([_LSg(_c) for _c in _all_pieces]),
                           [_LSg(_c) for _c in _all_pieces])
    except Exception:
        _piece_tree = None

    def _shared_end(_pt, _self_cs):
        _k2 = (round(_pt[0] * 2), round(_pt[1] * 2))
        if _end_cnt.get(_k2, 0) >= 2:
            return True
        if _piece_tree is not None:
            try:
                from shapely.geometry import Point as _Pt2
                _tree, _geoms = _piece_tree
                _self = [tuple(_c) for _c in _self_cs]
                for _j in _tree.query(_Pt2(_pt).buffer(0.75)):
                    _g = _geoms[int(_j)]
                    if list(_g.coords) == _self:
                        continue
                    if _g.distance(_Pt2(_pt)) <= 0.75:
                        return True
            except Exception:
                pass
        return False

    def _ext_ends(_cs, _half_m):
        _cs = [tuple(_c) for _c in _cs]
        _ext = False
        if len(_cs) >= 2 and _half_m > 0:
            if _shared_end(_cs[0], _cs):
                (x1, y1), (x2, y2) = _cs[0], _cs[1]
                _d = math.hypot(x2 - x1, y2 - y1) or 1.0
                _cs[0] = (x1 - (x2 - x1) / _d * _half_m,
                          y1 - (y2 - y1) / _d * _half_m)
                _ext = True
            if _shared_end(_cs[-1], _cs):
                (x1, y1), (x2, y2) = _cs[-1], _cs[-2]
                _d = math.hypot(x2 - x1, y2 - y1) or 1.0
                _cs[-1] = (x1 - (x2 - x1) / _d * _half_m,
                           y1 - (y2 - y1) / _d * _half_m)
                _ext = True
        return _cs, _ext

    def _split_plane(_cs):
        """中心线按铺装平面切分 → (面外段表, 面内段表)。"""
        if _plane_u is None:
            return [_cs], []
        try:
            from shapely.geometry import LineString as _LS3
            _L = _LS3([tuple(_c) for _c in _cs])
            if not _L.intersects(_plane_u):
                return [_cs], []

            def _parts(_g):
                if _g.is_empty:
                    return []
                if _g.geom_type == "LineString":
                    return [list(_g.coords)] \
                        if len(_g.coords) >= 2 else []
                return [list(_p.coords) for _p in _g.geoms
                        if _p.geom_type == "LineString"
                        and len(_p.coords) >= 2]
            return _parts(_L.difference(_plane_u)), \
                _parts(_L.intersection(_plane_u))
        except Exception:
            return [_cs], []

    for passes in (0, 1):
        for (hw, coords), plan in zip(roads, road_plans):
            sym = plan["symbol"]
            if sym == "532":
                # 台阶 532 专用绘制（双边线+横杠成带）
                if passes == 1:
                    for _pc in plan["pieces"]:
                        if len(_pc) >= 2:
                            _draw_steps(ax, _pc, mm,
                                        plan.get("width_m"),
                                        _lw(0.15), _lw(0.12))
                continue
            if sym in _BAND_EDGE and plan.get("as_line"):
                # v6.44（R6）：步道线符号（505 按线绘制，
                # ISSprOM 口径 0.35 mm 黑实线）——不成带、
                # 无套边。仅填充遍绘制。临摹三轮：穿铺装
                # 平面时在平面边界止线（面内段不画）。
                # r101 曾改黑白虚线 0.45 mm（Central Park
                # 拆解口径）；r104 回退（Lijian 2026-11-20
                # 21:42 点名「路为什么又降级了？变成虚线
                # 了」）：QE 帧实测 505 线 396 段/21,550 m
                # 全部虚线化、主步道网整片读作降级；QE 成
                # 图五窗（山顶环路/之字步道/花园路网/南带
                # 沿线/西林）主步道一律实线或实带、黑白虚
                # 线零出现，虚线只见于林地不明显小径
                # （506/507 类）。ISSprOM 505 本为实线
                # （v6.36 规格审计）——恢复 0.35 mm 黑实
                # 线、无白衬。16:05 普升裁定不动（符号仍
                # 505、仍线绘），改的只是线型呈现；显示与
                # 走廊物理谓词 corridor_line 解耦不变，植
                # 被切口不随本改移动。
                if passes == 1:
                    for _pc in plan["pieces"]:
                        if len(_pc) >= 2:
                            _out, _in = _split_plane(_pc)
                            for _seg in (_out if _in else [_pc]):
                                xs, ys = zip(*_seg)
                                ax.plot(
                                    xs, ys, color="black",
                                    lw=_lw(0.35), zorder=5,
                                    solid_capstyle="round",
                                    solid_joinstyle="round")
                continue
            if sym in _BAND_EDGE:
                _tot_pt, _fill_pt, _fill_c = _band_geom(plan)
                _half_m = (_tot_pt / MMPT) * mm / 2.0
                for _pc in plan["pieces"]:
                    if len(_pc) < 2:
                        continue
                    _out, _in = _split_plane(_pc)
                    if _in and _out:
                        # 穿界段：套边只在面外（平头收边），
                        # 面内段以平面色齐平填充（接缝处理，
                        # 临摹三轮）
                        if passes == 0:
                            for _seg in _out:
                                xs, ys = zip(*_seg)
                                ax.plot(xs, ys, color="black",
                                        lw=_tot_pt, zorder=4,
                                        solid_capstyle="butt",
                                        solid_joinstyle="round")
                        else:
                            for _seg in _out:
                                xs, ys = zip(*_seg)
                                ax.plot(xs, ys, color=_fill_c,
                                        lw=_fill_pt, zorder=5,
                                        solid_capstyle="butt",
                                        solid_joinstyle="round")
                            for _seg in _in:
                                xs, ys = zip(*_seg)
                                ax.plot(xs, ys,
                                        color=pal["paved"],
                                        lw=_fill_pt, zorder=5,
                                        solid_capstyle="butt",
                                        solid_joinstyle="round")
                        continue
                    _cs2, _ext = _ext_ends(_chaikin_capped(_pc),
                                           _half_m)
                    xs, ys = zip(*_cs2)
                    _cap = "butt" if _ext else "round"
                    if passes == 0:
                        ax.plot(xs, ys, color="black",
                                lw=_tot_pt, zorder=4,
                                solid_capstyle=_cap,
                                solid_joinstyle="round")
                    else:
                        ax.plot(xs, ys, color=_fill_c,
                                lw=_fill_pt, zorder=5,
                                solid_capstyle=_cap,
                                solid_joinstyle="round")
                continue
            if passes == 0:
                continue
            # 线状符号：503 实线 / 504/505/506/507/508 虚线
            # 族。虚线序列按「目标 mm ÷ 线宽 mm」折算
            # （matplotlib 序列乘线宽，v6.34 实测口径）；
            # 相位偏移由绘制计划给出（lw 单位）：清晰路口
            # 划段居中于交点、不明显路口间隔居中于交点、
            # 小桥一划居中跨水。虚线用 butt 端帽，相位所见
            # 即所测（round 端帽会把划段拉长半线宽）。
            if sym in _DASH:
                _lw_mm, _seq_mm = _DASH[sym]
                _seq = tuple(v / _lw_mm for v in _seq_mm)
            else:
                _lw_mm = _LINEW.get(sym, 0.35)
                _seq = None
            _line_pt = _lw(_lw_mm)
            _offs = plan.get("offsets") \
                or [0.0] * len(plan["pieces"])
            for _pc, _off in zip(plan["pieces"], _offs):
                if len(_pc) < 2:
                    continue
                xs, ys = zip(*_pc)
                kw = dict(color="black", lw=_line_pt, zorder=5,
                          solid_capstyle="round",
                          solid_joinstyle="round")
                if _seq:
                    kw["linestyle"] = (_off, _seq)
                    kw["dash_capstyle"] = "butt"
                ax.plot(xs, ys, **kw)
    # access 受限禁行线（v6.39 §六）：main 已按「access ∈
    # {private, no} 且道路记录 restricted（legacy 级别 5，
    # 受限最低类）」筛出段落，此处在道路层之上补画细紫线
    # ——受限路网此前只按地面实况符号绘制、图面零禁行表达
    # （Lynn 水厂 service 160 段 + path 70 段在数据里、图
    # 上读作可通）。紫线压在原符号之上，原路形仍可辨。
    for _fc in forbidden_roads or ():
        if len(_fc) >= 2:
            _fx, _fy = zip(*_fc)
            ax.plot(_fx, _fy, color=C_COURSE, lw=_lw(0.25),
                    zorder=5.5, solid_capstyle="round",
                    solid_joinstyle="round")
    # 桥（桥面底色 + 两侧边线，ISOM 人行桥/车行桥简化）
    for coords in bridges:
        if len(coords) < 2:
            continue
        bxs, bys = zip(*_chaikin_capped(coords))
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
        if bkind in ("wall", "retaining_wall"):
            # 墙体口径（r77，细节复查）：旧版固定
            # 1.6 pt（≈0.56 mm）粗黑线，花园石墙/
            # 水库围墙在图上成黑绳圈（QE 三处实
            # 测）；ISSprOM 513 墙为 0.14–0.18 mm
            # 素线，成图同处亦细线。挡土墙同科。
            ax.plot(bx, by, color="black", lw=_lw(0.18),
                    zorder=5, solid_capstyle="round",
                    solid_joinstyle="round")
        elif bkind == "hedge":
            ax.plot(bx, by, color="#3E7A34", lw=1.3, zorder=5,
                    solid_capstyle="round", solid_joinstyle="round")
        else:
            # 围栏（ISSprOM 516 素线口径，v6.54 临摹三
            # 轮）：旧口径 0.6 点线＋每 3 mm 一齿，图上
            # 读成黑绳/梳子（QE 花园西、球场东实测）；
            # 成图围栏是 0.3 mm 上下素线、无齿。
            ax.plot(bx, by, color="black", lw=_lw(0.30),
                    zorder=5, solid_capstyle="round",
                    solid_joinstyle="round")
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
    # v6.34（审计 R40）：201 尺寸按规范——ISOM 主线
    # 0.35 mm、齿 0.12 mm @0.5 mm CC；ISSprOM 主线
    # 0.50 mm、齿 0.18 mm @0.75 mm CC（均 × sf）。
    if style == "sprint":
        # v6.53（QE 临摹二轮，Lijian 2026-11-19「广场有
        # 很多黑色细折线」）：ISSprOM 0.50 是**不可通过**
        # 崖的规范值；OSM natural=cliff 不带可通过性，QE
        # 成图采石场边/台地边一律按可通过崖的克制口径画
        # （细线疏齿）。旧口径 0.50 主线＋0.6 齿在图上呈
        # 「黑毛毛虫」，压过广场与花园——改主线 0.30、
        # 齿 0.12 @0.60 CC、齿长 0.5。
        _cliff_main, _cliff_tooth, _cliff_cc = 0.30, 0.12, 0.60
        _cliff_tlen = 0.5
    else:
        _cliff_main, _cliff_tooth, _cliff_cc = 0.35, 0.12, 0.5
        _cliff_tlen = 0.6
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
            _draw_cliff(ax, _sg, mm, main_lw=_lw(_cliff_main),
                        teeth_lw=_lw(_cliff_tooth),
                        teeth_step=_cliff_cc * sf,
                        teeth_len=_cliff_tlen)
    # 土坎（ISOM 104，v6.36 S1）：DTM 候选坎顶线，主程序已按
    # DTM 梯度定向（行进方向右侧 = 下坡侧），棕色主线 + 齿。
    for _bk in banks:
        _draw_cliff(ax, _bk, mm, main_lw=_lw(0.2),
                    teeth_lw=_lw(0.12), teeth_step=0.5 * sf,
                    teeth_len=0.6, color=C_CONTOUR)
    # 平台边线（v6.50）：铺装系统内层级台地的轮廓——黑
    # 细线压在铺装面上，表示台阶分级（喷泉南台地口径）。
    for _pe in platform_edges:
        if len(_pe) >= 2:
            _pxs, _pys = zip(*_pe)
            ax.plot(_pxs, _pys, color="black", lw=_lw(0.13),
                    zorder=5.6, solid_capstyle="round")
    # 地貌符号上图（v6.38，Lijian 2026-11-16「地貌增加」）：
    # 高程全周判读达标的小丘/凹地画正式符号——小丘 ISOM
    # 111 棕色实心点、凹地 ISOM 114 棕色 V 形。未达标的
    # 山嘴/浅洼不是闭合地貌，不画符号（只进核勘清单）；
    # 达标者同样保留核勘项，图面符号属高程推测、待实勘
    # 复核——画上图与入清单并行不悖。
    for _lf in landforms:
        _lx, _ly, _ldesc = _lf[0], _lf[1], _lf[2]
        _lv = _lf[3] if len(_lf) > 3 else None
        if not (_lv and _lv.get("ok")):
            continue
        if _ldesc == "小丘":
            ax.add_patch(Circle((_lx, _ly), 0.25 * sf * mm,
                                facecolor=C_CONTOUR, edgecolor="none",
                                zorder=5))
        elif _ldesc == "凹地":
            _w2 = 0.45 * sf * mm
            _h2 = 0.35 * sf * mm
            ax.plot([_lx - _w2, _lx, _lx + _w2],
                    [_ly + _h2, _ly - _h2, _ly + _h2],
                    color=C_CONTOUR, lw=_lw(0.14), zorder=5,
                    solid_capstyle="round",
                    solid_joinstyle="round")
    # 点符号避让（v6.40，QE 复拆 §5）：landmark × 若压住崖
    # 线/道路中心线（间距 <0.9 mm 纸面），沿远离最近线段的
    # 方向微移（上限 1.6 mm 纸面），不让符号与线叠压；只动
    # landmark（参照物符号、位置容差大），其余点符号不动。
    _avoid_lines = []
    for _cs in cliffs or ():
        if len(_cs) >= 2:
            _avoid_lines.append(_cs)
    for _pl in (road_plans or ()):
        for _pc in _pl.get("pieces") or ():
            if len(_pc) >= 2:
                _avoid_lines.append(_pc)
    _avoid_bb = []
    for _cs in _avoid_lines:
        _xs = [p[0] for p in _cs]
        _ys = [p[1] for p in _cs]
        _avoid_bb.append((min(_xs), min(_ys), max(_xs), max(_ys)))

    def _nudge_landmark(_x, _y):
        _clear = 0.9 * mm
        _bd, _bpx, _bpy = None, 0.0, 0.0
        for _cs, (_x0, _y0, _x1, _y1) in zip(_avoid_lines, _avoid_bb):
            if _x < _x0 - _clear or _x > _x1 + _clear \
                    or _y < _y0 - _clear or _y > _y1 + _clear:
                continue
            for (_ax, _ay), (_bx, _by) in zip(_cs, _cs[1:]):
                _dx, _dy = _bx - _ax, _by - _ay
                _L2 = _dx * _dx + _dy * _dy
                _t = 0.0 if _L2 == 0 else max(0.0, min(1.0, (
                    (_x - _ax) * _dx + (_y - _ay) * _dy) / _L2))
                _qx, _qy = _ax + _t * _dx, _ay + _t * _dy
                _d = math.hypot(_x - _qx, _y - _qy)
                if _bd is None or _d < _bd:
                    _bd, _bpx, _bpy = _d, _qx, _qy
        if _bd is not None and _bd < _clear:
            _shift = min(_clear - _bd + 0.1 * mm, 1.6 * mm)
            if _bd > 1e-9:
                _ux, _uy = (_x - _bpx) / _bd, (_y - _bpy) / _bd
            else:
                _ux, _uy = 0.0, 1.0
            return _x + _ux * _shift, _y + _uy * _shift
        return _x, _y

    # 独立树（ISOM 417 突出大树）：v6.39 §七换形——旧版
    # 空心粗环半径 0.8 mm（纸面 ø1.6 mm、含线宽实测
    # 2.0–2.3 mm）为成图实心树点（ø≈0.36–0.67 mm）的
    # 5.6 倍；改实心绿点，纸面 ø0.7 mm（半径 0.35 mm，
    # 按本图既有口径以 mm（地面米/纸面 mm）换算），与成
    # 图量级一致。选画过滤在 main 的综合阶段。
    for x, y, kind in points:
        if kind == "tree":
            ax.add_patch(Circle((x, y), 0.35 * mm,
                                facecolor=C_TREE, edgecolor="none",
                                zorder=6))
        elif kind == "tree_dot":
            # 真位置树点（v6.40）：疏化成簇树的原位表达——
            # 学 QE 成图 417 画法：短距离 = 绿色圆圈（半径
            # 0.65 mm、ø1.3 mm，成图实测 1.3–1.8 mm@4000 的
            # 下限档），林地 = 实心小点（半径 0.3 mm × sf）。
            # 位置即 OSM 真实树位，无树位数据处不产生此点。
            if style == "sprint":
                ax.add_patch(Circle((x, y), 0.65 * mm, fill=False,
                                    edgecolor=C_TREE, lw=_lw(0.14),
                                    zorder=6))
            else:
                ax.add_patch(Circle((x, y), 0.3 * sf * mm,
                                    facecolor=C_TREE, edgecolor="none",
                                    zorder=6))
        elif kind == "dot402":
            # 402 点屏（r107 质地通道）：点位由真实树位证据
            # 场在 main 质地通道生成（非无据规则撒点，守
            # v6.40 废止令本旨）；ø0.5 mm 实心绿点（408
            # 绿），zorder 在面填充之上、线划之下——线划
            # 穿过点屏时压点（成图口径）。
            ax.add_patch(Circle((x, y), 0.25 * mm,
                                facecolor=pal["veg_walk"],
                                edgecolor="none", zorder=1.05))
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
            # ISOM/ISSprOM 204 石块：黑色实心**圆点** ø0.4 mm
            # （林地）/ ø0.6 mm（短距离）@基准 × sf。v6.34
            # （审计 R42）：旧版画实心三角——那是 207 石群
            # 的符号，单石被读成石群，语义错位，现改圆点。
            ax.add_patch(Circle((x, y),
                                (0.3 if style == "sprint" else 0.2)
                                * sf * mm,
                                facecolor="black", edgecolor="none",
                                zorder=6))
        elif kind == "bench":
            # 长凳不上图面（Lijian 2026-11-16 斜叉投诉定位）：
            # ISOM/ISSprOM 无长凳图面符号，旧版 1.8×0.6 mm 黑
            # 矩形（不旋转、满图黑杠、成排成梳）不是任何标准
            # 符号。长凳保留在 feature_pts 作检查点特征候选
            # （点说明里可用），图面不画。野餐桌同理（下）。
            pass
        elif kind == "drinking_water":
            # 饮水点不上图面（v6.39 §七）：organize 已从绘制
            # 集剔除并计数，此处保留 pass 分支防旧调用直传。
            pass
        elif kind == "fountain":
            # 喷泉（v6.39 §七）：旧版蓝色 ◎ 系自创字形，废
            # 除；改 ISSprOM 540 特殊地物 ○——黑圈、纸面
            # ø1.2 mm（半径 0.6 mm 按 mm 口径换算）。二选一
            # 取 ○ 而非并入水面：喷泉多在铺装广场上、并入
            # 水面会把硬地误读为水体。
            ax.add_patch(Circle((x, y), 0.6 * mm, fill=False,
                                edgecolor="black", lw=1.0, zorder=6))
        elif kind == "picnic_table":
            # 野餐桌不上图面（同长凳口径）：无标准图面符号，
            # 保留 feature_pts 候选即可。
            pass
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
        elif kind == "landmark":
            # 人造地标（v6.39 §七）：纪念碑/石堆/雕像等显著
            # 人造地物改 ISOM/ISSprOM 539 × 字形——旧版黑矩
            # 形系自创字形，废除。× 由两条对角线构成，纸面
            # 尺寸约 1.3 mm（半幅 0.65 mm 按 mm 口径换算，
            # 与成图量测 × 1.3 mm 一致）。
            # v6.40（QE 复拆 §5）：描边旧值 lw=1.1 pt ≈
            # 0.39 mm、约规范 1.6 倍，且圆头端帽向外延出、
            # 有效墨迹 ≈1.7 mm——改 0.2 mm 级描边＋平头端
            # 帽（墨迹不再外延）；落点先过 _nudge_landmark
            # 避让（不压崖线/道路）。
            x, y = _nudge_landmark(x, y)
            _lh = 0.65 * mm
            ax.plot([x - _lh, x + _lh], [y - _lh, y + _lh],
                    color="black", lw=_lw(0.2), zorder=6,
                    solid_capstyle="butt")
            ax.plot([x - _lh, x + _lh], [y + _lh, y - _lh],
                    color="black", lw=_lw(0.2), zorder=6,
                    solid_capstyle="butt")
    # 山顶/高程点（黑点 + 高程注记，ISOM 技术符号）
    # v6.34（审计 R62）：603 高程点规范 ø0.3 mm @基准 × sf；
    # 旧版半径 0.38 mm（ø0.76）约为规范 2.5 倍。
    for _px, _py, _ele, _nm in peaks:
        ax.add_patch(Circle((_px, _py), 0.15 * sf * mm,
                            facecolor="black",
                            edgecolor="none", zorder=8))
        # v6.52 临摹修正：sprint 图面不注峰名/高程文字——
        # 城市公园的「山顶」只是园内高点，成图（GVOC QE）
        # 不注 Little Mountain 与 127，两行文字压在广场上
        # 只剩杂物；603 高程点圆点保留。forest 口径不变。
        if style == "sprint":
            _ele, _nm = "", ""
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
    # 磁北线（ISOM/ISSprOM 601：林地图间距代表地面 300 米；
    # 短距离图面 30 mm；实图惯例不带箭头）。投影已按磁偏角
    # 校正（v6.18）：图面竖直 = 磁北，是 WMM2025 算出来的
    # 竖直，不是把竖直定义成磁北。颜色/线宽/间距可调。
    # v6.34（审计 R51/R52/R54）：默认色由红色 #E30613 改为
    # 规范蓝 #009EE0（用户 2026-11-14 改判批准，红色定版
    # 撤销；颜色仍可调）；默认线宽 0.34 pt = 蓝线规范
    # 0.12 mm（旧 0.45 pt = 0.159 mm 偏粗）；去掉旧版
    # alpha=0.55 半透明（非规范式样）；短距离默认间距
    # 25 → 30 mm（ISSprOM 601）。
    if north_spacing:
        spacing = (north_spacing if style == "forest"
                   else north_spacing * mm)
    else:
        spacing = 300.0 if style == "forest" else 30 * mm
    nx0 = math.ceil(-half_w / spacing)
    for k in range(nx0, int(half_w // spacing) + 1):
        x = k * spacing
        ax.plot([x, x], [-half_h, half_h], color=north_color,
                lw=north_lw, zorder=7)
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
    # 比例尺 0-300m（图内左下）。图体模式下不画：比例尺条由
    # 编辑器稿纸统一出唯一一套（双尺即 Lijian 2026-11-17
    # 评审第 2 条的病根之一）。
    if not body_only:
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
    # ============ 顶部紧凑信息带（单位：mm，v6.40） ============
    # v6.3 紧凑信息块内容不变（比例尺/等高距/规范/磁偏角/
    # 路线行），载体由整高右栏改为地图上方 17 mm 横带：
    # 左列比例尺＋等高距·磁偏角，右列规范名＋路线行，带下
    # 一条分隔线。说明表与图例仍不印到图上（网页右侧面板）。
    if not body_only:  # 图体模式：无顶部信息带（编辑器稿纸统一出家具）
        style_name = "短距离 ISSprOM 2019-2" if style == "sprint" else "林地 ISOM 2017-2"
        if has_course and mode == "score":
            _sline = (f"积分赛 · {len(controls)} 个检查点"
                      f" · 总分 {score_total or 0} 分")
            if time_limit:
                _sline += f" · 限时 {time_limit} 分钟"
        elif has_course:
            _sline = (f"路线全长 约 {total_len:.0f} 米 · 爬升 约 {climb:.0f} 米"
                      f" · {len(controls)} 个检查点")
        else:
            _sline = "无路线（底图）"
        sb = fig.add_axes([8 / fig_w_mm, (10 + map_h_mm) / fig_h_mm,
                           map_w_mm / fig_w_mm, 17 / fig_h_mm])
        sb.set_xlim(0, map_w_mm)
        sb.set_ylim(0, 17)
        sb.axis("off")
        sb.text(0, 16.2, f"比例尺 1:{scale}", fontsize=12.5,
                fontweight="bold", va="top")
        sb.text(map_w_mm, 16.2, f"{style_name}（简化）", fontsize=7.8,
                va="top", ha="right", color="#333333")
        # 磁偏角如实表述（v6.18）：投影按此角校正，图面竖直即磁北
        sb.text(0, 8.8,
                f"等高距 {interval:g} 米 · 磁偏角 {decl_deg:+.1f}°"
                " · 磁北线竖直（磁北）",
                fontsize=7.8, va="top", color="#333333")
        sb.text(map_w_mm, 8.8, _sline, fontsize=7.8, va="top",
                ha="right", color="#333333")
        sb.plot([0, map_w_mm], [1.0, 1.0], color="#999999", lw=0.7)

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
    # 页脚（图面不再印标题与徽标，v6.3 按用户标注）。
    # v6.40 规范统一（Lijian 2026-11-17 评审）：页脚署名行
    # 的规范标注跟随样式（sprint→ISSprOM 2019-2、forest→
    # ISOM 2017-2），与顶部信息带同口径，全图只用一套规范，
    # 不再混用。比例尺全图亦只留一套：图内左下 0–300 m 条。
    # 图体模式：无页脚文字（编辑器稿纸统一出家具）。
    if not body_only:
        _spec_tok = "ISSprOM 2019-2" if style == "sprint" else "ISOM 2017-2"
        fig.text(0.99, 0.018,
                 "Training map - auto-generated, not field-checked. "
                 "Data: (c) OpenStreetMap contributors (ODbL); elevation: "
                 + ("HRDEM (NRCan LiDAR DTM, Open Government Licence - Canada)."
                    if elev_source == "hrdem" else
                    "Copernicus DEM GLO-30 (ESA/Airbus, Copernicus Programme)."
                    if elev_source == "glo30" else "SRTM via OpenTopoData.")
                 + (" Elevation grade: competition (1 m DTM)."
                    if elev_source == "hrdem" else
                    " Elevation grade: SCHEMATIC ONLY (30 m-class data; "
                    "contours indicative, not for competition use).")
                 + f" Spec: {_spec_tok} (simplified).",
                 fontsize=7, ha="right", color="#666666")
    fig.savefig(f"{out_base}.png", dpi=600)
    fig.savefig(f"{out_base}.pdf")
    plt.close(fig)


# ---------------- 主流程 ----------------

def _road_corridor_defence(areas, canopy_draw, road_plans,
                           mask_mode=None):
    """护栏①路廊末端防御（r117；v6.56 治理 G2 化）。

    工序声明（declaration）：
      width_source：road_plans 的记录 width_m（缺失回退
        7.0 m），半宽下限 0.7 m——物理记录宽，与纸面绘制
        线宽无关：改显示线宽不改变本工序的任何切除；
      geometry_layer：车行道路中心线 pieces 按记录半宽
        缓冲构成路廊；
      excluded_highways：步行类（footway/path/steps/
        cycleway/bridleway/pedestrian/corridor）不入廊
        （线符号压面属正常制图）；
      cut_kinds：判级植被面＋身份地面（_CUT_K）；
      mask_mode："road"（v6.56 修复：掩膜仅车行路廊
        缓冲）或 "legacy"（r117–r119 旧口径：全部铺装面
        并集 ∪ 路廊缓冲——把床体的铺装基底误当路廊，
        身份地面被自身基底差分，见 batch1-r117/
        purple-bed-trace.md；仅供行为保持回放）。
        缺省读 env ORIMAP_R117_ROADCUT_MASK（默认 road）。
    每次切除（损失 ≥1 m²）向治理变更日志留记录：对象
    kind/质心/切前/切后面积，及损失与铺装面并集、与路廊
    缓冲的重叠分解——无探针对象同样在册（治理 G2/G4）。
    回归断言（road 模式）：身份地面类的损失必须全部由
    路廊缓冲解释，否则 ⚠ 报警（防铺装并集再混入掩膜）。
    返回 (areas, canopy_draw, stats)。"""
    from shapely.geometry import LineString as _LS
    from shapely.ops import unary_union as _uu
    from generalisation import _polygonal_parts as _pparts
    if mask_mode is None:
        mask_mode = os.environ.get(
            "ORIMAP_R117_ROADCUT_MASK", "road")
    _CUT_K = ("veg_slow", "veg_walk", "veg_fight",
              "under_slow", "under_fight", "park", "garden",
              "flowerbed", "bed_lav", "bed_purple",
              "bed_purple_base", "island")
    _IDENT_K = ("park", "garden", "flowerbed", "bed_lav",
                "bed_purple", "bed_purple_base", "island")
    _EXCL_HW = ("footway", "path", "steps", "cycleway",
                "bridleway", "pedestrian", "corridor")
    _paved_ps = [p for k, p in areas
                 if k == "paved" and p is not None
                 and not p.is_empty]
    _paved_u = _uu(_paved_ps) if _paved_ps else None
    _road_ps = []
    _width_src = {"recorded": 0, "default": 0}
    for _pl in road_plans or []:
        if _pl.get("hw") in _EXCL_HW:
            continue
        if _pl.get("width_m"):
            _width_src["recorded"] += 1
            _hw = max(_pl["width_m"] / 2.0, 0.7)
        else:
            _width_src["default"] += 1
            _hw = max(7.0 / 2.0, 0.7)
        for _pc in _pl.get("pieces") or []:
            if len(_pc) >= 2:
                _road_ps.append(_LS(_pc).buffer(_hw))
    _road_u = _uu(_road_ps) if _road_ps else None
    if mask_mode == "legacy":
        _parts = list(_paved_ps) + list(_road_ps)
    else:
        _parts = list(_road_ps)
    stats = {"mask_mode": mask_mode, "n": 0, "total": 0.0,
             "canopy_n": 0, "canopy_total": 0.0,
             "identity_lost": 0.0, "by_kind": {},
             "width_source": _width_src,
             "mask_area": 0.0, "road_area":
             round(_road_u.area, 1) if _road_u else 0.0,
             "paved_area":
             round(_paved_u.area, 1) if _paved_u else 0.0,
             "assert_alarms": []}
    if not _parts:
        return areas, canopy_draw, stats
    _mask_u = _uu(_parts)
    stats["mask_area"] = round(_mask_u.area, 1)

    def _cut(lst, is_canopy):
        out = []
        for _k, _p in lst:
            if _p is None or _p.is_empty or _k not in _CUT_K:
                out.append((_k, _p))
                continue
            try:
                _d = _p.difference(_mask_u)
            except Exception:
                out.append((_k, _p))
                continue
            _lost = _p.area - _d.area
            if _lost >= 1.0:
                _ov_paved = _ov_road = 0.0
                try:
                    _lost_g = _p.intersection(_mask_u)
                    if _paved_u is not None:
                        _ov_paved = _lost_g.intersection(
                            _paved_u).area
                    if _road_u is not None:
                        _ov_road = _lost_g.intersection(
                            _road_u).area
                except Exception:
                    pass
                _gov.CHANGES.add(
                    "road_corridor_defence", _k,
                    (_p.centroid.x, _p.centroid.y),
                    _p.area, _d.area,
                    f"路廊末端防御（mask={mask_mode}；宽度来源"
                    f"＝道路记录 width_m，缺失回退 7.0 m）",
                    stage="post_tex->final",
                    extra={
                        "src": "canopy" if is_canopy
                        else "areas",
                        "overlap_paved_m2":
                        round(_ov_paved, 1),
                        "overlap_road_m2":
                        round(_ov_road, 1)})
                if is_canopy:
                    stats["canopy_n"] += 1
                    stats["canopy_total"] += _lost
                else:
                    stats["n"] += 1
                    stats["total"] += _lost
                stats["by_kind"][_k] = stats["by_kind"].get(
                    _k, 0.0) + _lost
                if _k in _IDENT_K:
                    stats["identity_lost"] += _lost
                    if mask_mode == "road" and \
                            _ov_road < _lost - 0.5:
                        stats["assert_alarms"].append(
                            f"{_k}@({_p.centroid.x:+.0f},"
                            f"{_p.centroid.y:+.0f}) 损失 "
                            f"{_lost:.1f} m² 中仅 {_ov_road:.1f}"
                            f" 由路廊解释")
            for _q in (_pparts(_d)
                       if not _d.is_empty else []):
                if _q.area >= 5.0:
                    out.append((_k, _q))
        return out

    areas = _cut(areas, False)
    canopy_draw = _cut(canopy_draw, True)
    return areas, canopy_draw, stats


def _garden_path_cut(areas, road_plans):
    """园内路切开（r121 G4）：garden 面按园内步行线走廊差分，
    让园内步道露出——成图采石场花园足迹内铺装路 1,192 m²
    （21.3%），r120 仅 145 m²（路被整张园面埋掉）。
    作用域：只切 garden 面；只认线走廊（footway/path/steps/
    cycleway/pedestrian 中心线按记录半宽＋0.25 m 缓冲），
    绝不切铺装面（床坐在铺装面上，切面会把床删掉——
    batch-1 紫床事故的教训）。与路廊防御分工：防御切车行
    廊、此处切步行廊；步行线压植被面属正常制图，故只切
    garden、不切植被面。每次切除（≥1 m²）入治理变更日志。
    返回 (areas, stats)。"""
    from shapely.geometry import LineString as _LS
    from shapely.ops import unary_union as _uu
    from generalisation import _polygonal_parts as _pparts
    _WALK = ("footway", "path", "steps", "cycleway",
             "pedestrian", "bridleway", "corridor")
    stats = {"n": 0, "total": 0.0, "list": []}
    _ps = []
    for _pl in road_plans or []:
        if _pl.get("hw") not in _WALK:
            continue
        _w = _pl.get("width_m") or 2.5
        _hw = max(float(_w) / 2.0, 1.25) + 0.25
        for _pc in _pl.get("pieces") or []:
            if len(_pc) >= 2:
                _ps.append(_LS(_pc).buffer(_hw))
    if not _ps:
        return areas, stats
    _mask = _uu(_ps)
    out = []
    for _k, _p in areas:
        if _k != "garden" or _p is None or _p.is_empty:
            out.append((_k, _p))
            continue
        try:
            _d = _p.difference(_mask)
        except Exception:
            out.append((_k, _p))
            continue
        _lost = _p.area - _d.area
        if _lost >= 1.0:
            _gov.CHANGES.add(
                "garden_path_cut", _k,
                (_p.centroid.x, _p.centroid.y),
                _p.area, _d.area,
                "园内路切开（步行线走廊缓冲，r121 G4）",
                stage="post_tex->final")
            stats["n"] += 1
            stats["total"] += _lost
            stats["list"].append(
                (round(_p.centroid.x), round(_p.centroid.y),
                 round(_lost, 1)))
        for _q in (_pparts(_d) if not _d.is_empty else []):
            if _q.area >= 5.0:
                out.append((_k, _q))
    return out, stats


def main():
    _gov.reset()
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
    ap.add_argument("--north-color", default="#009EE0",
                    help="磁北线颜色（默认 #009EE0，ISOM 601 规范蓝；"
                         "2026-11-14 用户改判，此前红色定版撤销）")
    ap.add_argument("--north-width", type=float, default=0.34,
                    help="磁北线线宽 pt（默认 0.34 = 蓝线规范 0.12 mm）")
    ap.add_argument("--north-spacing", type=float, default=None,
                    help="磁北线间距：短距离图为图面毫米、林地图为"
                         "地面米（ISOM 601 口径）；留空用规范值"
                         "（短距离 30mm / 林地 300m）")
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
    ap.add_argument("--body-only", action="store_true",
                    help="只出图体：无顶部信息带/图内比例尺条/页脚文字，"
                         "图纸恰等于地图幅面（编辑器链路专用；独立版默认关）")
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
    # 治理 G1/G4：首次交接复验（organise 出口已打标）＋阶段快照
    _gov.validate_pairs(areas, org_meta["area_meta"],
                        "main 入口（organise 首次交接）")
    _gov.TRACE.snapshot("organise", areas)
    # 禁区走廊（v6.24）：小径类虚线穿越禁区时，从禁区面里
    # 减掉两侧走廊（数据层处理，渲染与 .omap 共用此几何）
    import generalisation as _gen
    oob, oob_corridors = _gen.cut_oob_corridors(oob, roads,
                                                scale / 1000.0)
    if oob_corridors:
        print(f"  禁区走廊：{oob_corridors} 处小径穿越禁区，"
              f"已留 0.4 mm 白走廊")
    # 实勘判读回灌（Lijian 2026-11-16 定）：field-feedback/
    # 里的判读包是最新的数据层——广场判读改铺装面并压掉
    # 面内路径、「不存在」判读压段，先于一切综合与定级。
    try:
        import feedback as _fb
        from pathlib import Path as _Path
        areas, roads, _fb_applied = _fb.apply_field_feedback(
            areas, roads, org_meta, buildings, proj, half_w, half_h,
            _Path(__file__).with_name("field-feedback"))
        for _a in _fb_applied:
            print(f"  回灌：{_a['item']} {_a['detail']}")
        # 治理 G1：回灌是合法改形点——验计数契约后刷新
        # 指纹（_fid 保留），后续 carried 校验只抓真错位，
        # 不误报实勘改形
        _gov.validate_counts(areas, org_meta["area_meta"],
                             "field-feedback 回灌后")
        _gov.stamp_pairs(areas, org_meta["area_meta"],
                         prefix="fb")
    except Exception as _e:
        print(f"  回灌跳过（{_e}）")
        _fb_applied = []
    style = args.style
    if style == "auto":
        style = "sprint" if scale <= 5000 else "forest"
    print(f"  面状地物 {len(areas)}、建筑 {len(buildings)}、道路/小径 {len(roads)}、"
          f"点地物 {len(points)}、候选地物点 {len(feature_pts)}、图式 {style}")
    # 栅栏长度门（T-5 裁定，场地分规）：sprint 不
    # 设门、只补两端连通的短段缺口；forest <9 m
    # 补不了缺口的省略。保护区环省略已在 organize
    # 先行（口径不变）。
    try:
        barriers, _fg_st = _gen.fence_gate(
            barriers, buildings, style, half_w, half_h)
        if _fg_st.get("fence"):
            print(f"  综合：栅栏 {_fg_st['fence']} 段"
                  f"（短段 <9 m {_fg_st['short']}、缺口"
                  f"补齐 {_fg_st['extended']}、省略 "
                  f"{_fg_st['dropped']}，T-5 "
                  f"{'forest 门' if style == 'forest' else 'sprint 不设门'}）")
    except Exception as _fe2:
        print(f"  综合：栅栏长度门跳过（{_fe2}）")
    if org_meta.get("track_annuli"):
        print(f"  跑道环带：{org_meta['track_annuli']} 处"
              "（leisure=track 环/无标签同心双环识别，v6.39）")
    if org_meta.get("unidentified_rings"):
        print(f"  未识别闭合环 {len(org_meta['unidentified_rings'])} 个"
              "（无标签单环，已画细轮廓，待定性）")
    _park_om = org_meta.get("parking_omitted") or {}
    if _park_om.get("parking_space") or _park_om.get("parking_aisle"):
        print(f"  停车场细节省略：逐车位 "
              f"{_park_om.get('parking_space', 0)} 个、车道线 "
              f"{_park_om.get('parking_aisle', 0)} 段不落图"
              "（v6.39 停车场口径：只画铺装底 + 隔离带，"
              "有据省略、分类层过滤）")
    if org_meta.get("drinking_water_omitted"):
        print(f"  饮水点省略：{org_meta['drinking_water_omitted']} 个"
              "不上图面（v6.39 显著性过滤，有据省略；"
              "仍留检查点特征候选）")
    for _mk, (_mb, _ma) in (org_meta.get("area_merge_stats")
                            or {}).items():
        print(f"  综合：相接同类面合并 {_mk} {_mb} → {_ma} 面"
              "（广场/球场几何并集，类别不变，v6.39）")
    # 公园并集（v6.39 §六紫否决用）：须在公园让位（下方会
    # 把 park 面按覆盖差分缩小）之前按原始 park 面留存。
    _park_union0 = None
    try:
        _pp0 = [p for k, p in areas if k == "park"]
        _park_union0 = unary_union(_pp0) if _pp0 else None
    except Exception:
        _park_union0 = None

    print("拉取高程并生成等高线…")
    _xs, _ys, _grid, elev_source = fetch_elevation_smart(proj, half_w, half_h)
    elev = (_xs, _ys, _grid)
    src_cn = {"hrdem": "HRDEM（加拿大 LiDAR 1 米）",
              "glo30": "Copernicus DEM GLO-30（30 米）"}.get(
                  elev_source, "SRTM")
    print(f"  高程来源：{src_cn}，网格 {_grid.shape[1]}×{_grid.shape[0]}"
          + ("，精度等级：竞赛级" if elev_source == "hrdem"
             else "，精度等级：地形示意级（30 m 级数据，等高线仅示意）"))
    landform_xy = []
    if half_w >= 500:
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
                  f"{src_cn} 推测；全周判读达标 {len(_ok)} 个画"
                  f"地貌符号上图＋作检查点候选，未达标的判山嘴/"
                  f"浅洼、只进核勘清单）")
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
    _purple_cancelled = []   # v6.39 碎片取消面（§六，见下）
    _res_faces = []
    # v6.40 住宅语境集：被穿行/否决/碎片规则取消涂紫的住宅
    # 面几何——紫取消了、街区语境还在，须交给植被裁决作建
    # 成区语境（否则冠层把住宅街区涂成连续绿，评审第 3 条）。
    _res_ctx = []
    if style == "sprint":
        _road_lines = _gen.public_road_lines(roads,
                                             org_meta["road_meta"])
        (areas, org_meta["area_meta"], _res_faces,
         _res_cancelled, _res_cancelled_faces) = \
            _gen.infer_sprint_residential(
                areas, org_meta["area_meta"], buildings, _road_lines)
        # 治理 G1：配对返回后携带校验＋新对象补标
        _gov.validate_carried(areas, org_meta["area_meta"],
                              "infer_sprint_residential 返回")
        _gov.stamp_pairs(areas, org_meta["area_meta"],
                         prefix="rs")
        _res_ctx += _res_cancelled_faces
        if _res_faces:
            print(f"  综合：建筑密度推定住宅地 {len(_res_faces)} 片"
                  "（OSM 住宅面未覆盖处，短距离禁入画法）")
        if _res_cancelled:
            print(f"  综合：推定住宅地 {_res_cancelled} 片内部有"
                  "公共路穿行，取消禁入紫（Lijian 穿行规则）")
        # OSM 直标住宅面同规（Lijian 2026-11-16）：内部有公共
        # 路穿行的整片不画禁入紫，按地面实况绘制（建筑、道路
        # 与其余地物照常上图）；无穿行证据的直标面照旧涂紫。
        # 治理 G1（v6.56）：本块及紧随的公园否决/紫碎片两块
        # 旧代码只重建 areas、不动 area_meta——其后
        # grade_canopy_faces/osm_veg_records 按 zip 消费，
        # 被删面之后的所有证据整体错位（平行契约活事故）。
        # 修复：三块重建时同步 area_meta。env
        # ORIMAP_GOV_META_SYNC=0 恢复旧口径，仅供 v6.55
        # 行为保持回放（回放时校验相应放行并公告）。
        _META_SYNC = os.environ.get(
            "ORIMAP_GOV_META_SYNC", "1") != "0"
        _kept_areas, _osm_cancelled = [], 0
        _kept_meta = []
        for (_k, _p), _m in zip(areas, org_meta["area_meta"]):
            if _k == "residential" and _road_lines and \
                    _gen.through_crossing_len(_p, _road_lines) \
                    >= 15.0:
                _osm_cancelled += 1
                _res_ctx.append(_p)
                continue
            _kept_areas.append((_k, _p))
            _kept_meta.append(dict(_m) if isinstance(_m, dict) else _m)
        if _osm_cancelled:
            areas = _kept_areas
            if _META_SYNC:
                org_meta["area_meta"] = _kept_meta
            print(f"  综合：OSM 直标住宅面 {_osm_cancelled} 片内部"
                  "有公共路穿行，取消禁入紫（Lijian 穿行规则）")
        # 公园语义否决（v6.39 §六）：推断紫面与 leisure=park
        # 面相交——质心落在公园并集内，或交集 ≥该面面积
        # 50%——整面取消涂紫（Lynn Inter River Park 反例：
        # 公园北缘整块推断紫压住公园开敞地）。infer 内部虽
        # 已按 cover 差分公园，此处按原始公园并集再设一道
        # 语义否决，防公园面在差分口径外（分类差异/回灌）
        # 漏网。被否决面从 areas 与 _res_faces 同步移除，
        # 不入紫核对清单（紫从未落图，无可核对）。
        if _park_union0 is not None and _res_faces:
            _veto_ids = set()
            for _sp in _res_faces:
                try:
                    _in_park = _park_union0.contains(
                        _sp.representative_point())
                    _ov = _sp.intersection(_park_union0).area
                    if _in_park or (_sp.area > 0
                                     and _ov >= 0.5 * _sp.area):
                        _veto_ids.add(id(_sp))
                except Exception:
                    pass
            if _veto_ids:
                _res_ctx += [_sp for _sp in _res_faces
                             if id(_sp) in _veto_ids]
                _res_faces = [_sp for _sp in _res_faces
                              if id(_sp) not in _veto_ids]
                _pairs_v = [((_k, _p), _m)
                            for (_k, _p), _m
                            in zip(areas,
                                   org_meta["area_meta"])
                            if id(_p) not in _veto_ids]
                areas = [_kp for _kp, _m in _pairs_v]
                if _META_SYNC:
                    org_meta["area_meta"] = \
                        [_m for _kp, _m in _pairs_v]
                print(f"  综合：公园语义否决推断紫 "
                      f"{len(_veto_ids)} 片（质心在公园内或与"
                      "公园交集 ≥50%，取消涂紫，v6.39）")
        # 高密建成区碎片停紫（v6.39 §六，Downtown D7）：紫面
        # 在图框内的实际落图面积 <100 m²（大住宅多边形伸入
        # 框内只剩一条碎屑，基线 downtown 45 片共 695 m²
        # 即此类噪点），且所在区域建筑密度高——判据写明：
        # 框内建筑总数 >400 栋（高密建成区，与 §八市区建筑
        # 合并同阈值）——则不涂紫。碎片面从 areas 移除并记
        # 入 _purple_cancelled，拟经 purple_faces 以「碎片
        # 取消」来源转入册（build_survey_items 若不收取消
        # 类来源，则只日志计数，见核勘接线处）。
        if len(buildings) > 400:
            try:
                from shapely.geometry import box as _fbox
                _frame_poly = _fbox(-half_w, -half_h,
                                    half_w, half_h)
                _kept2, _frag_n, _frag_a = [], 0, 0.0
                _kept2_meta = []
                for (_k, _p), _m in zip(
                        areas, org_meta["area_meta"]):
                    if _k == "residential":
                        try:
                            _clip_a = _p.intersection(
                                _frame_poly).area
                        except Exception:
                            _clip_a = _p.area
                        if _clip_a < 100.0:
                            _frag_n += 1
                            _frag_a += _clip_a
                            _purple_cancelled.append((_p, _clip_a))
                            _res_ctx.append(_p)
                            continue
                    _kept2.append((_k, _p))
                    _kept2_meta.append(dict(_m) if isinstance(_m, dict) else _m)
                if _frag_n:
                    areas = _kept2
                    if _META_SYNC:
                        org_meta["area_meta"] = _kept2_meta
                    _res_faces = [_sp for _sp in _res_faces
                                  if id(_sp) in
                                  {id(_p) for _k, _p in areas
                                   if _k == "residential"}]
                    print(f"  综合：高密建成区紫碎片取消 "
                          f"{_frag_n} 片（框内落图面积 <100 m²、"
                          f"框内建筑 {len(buildings)} 栋 >400，"
                          f"框内落图合计 {_frag_a:.1f} m²"
                          + ("，均为框外零落图面" if _frag_a < 0.05
                             else "")
                          + "，不涂紫、拟转入册，v6.39）")
            except Exception as _e:
                print(f"  综合：紫碎片取消跳过（{_e}）")

    # 冠层植被分级（HRDEM DSM−DTM）：只作背景层，OSM 植被面优先。
    # 块中心落在建筑面或城区用地（paved）内的块剔除，避免居民区
    # 被 DSM−DTM 的建筑高度差误判成林地。
    canopy, veg_note = [], None
    try:
        _mask_parts = list(buildings) + [p for k, p in areas
                                         if k in ("paved", "residential")]
        # v6.40：被取消涂紫的住宅面同样进冠层掩膜——取消的
        # 只是紫，街区内的建筑高度差不该再生成林冠块（与
        # 保留紫面的既有掩膜口径一致）。
        _mask_parts += _res_ctx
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
    # 治理 G1：只读消费（按平行契约读证据）前携带校验。
    # 回放模式（META_SYNC=0）下住宅取消三块保持旧口径、
    # 平行契约已知失同步，校验放行并公告（仅回放可用）。
    if os.environ.get("ORIMAP_GOV_META_SYNC", "1") != "0":
        if style == "forest":
            # forest 口径：前缀契约（见 forest_builtup 处注）
            _cov_m = _gov.validate_prefix(
                areas, org_meta["area_meta"],
                "grade_canopy_faces 消费前")
            _gov.PROCS.set(
                "area_meta_coverage",
                "degraded" if _cov_m < 1.0 else "changed",
                f"area_meta 覆盖 {len(org_meta['area_meta'])}/"
                f"{len(areas)} 面（forest 前缀口径：前缀后派生"
                f"面无证据记录，zip 消费方按前缀读）")
        else:
            _gov.validate_carried(areas, org_meta["area_meta"],
                                  "grade_canopy_faces 消费前")
    else:
        print("  治理：⚠ 回放模式 META_SYNC=0——住宅取消块"
              "保持 v6.55 旧口径（areas/area_meta 失同步为"
              "已知旧行为），消费前校验放行")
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
    if os.environ.get("ORIMAP_GOV_META_SYNC", "1") != "0":
        if style == "forest":
            _gov.validate_prefix(areas,
                                 org_meta["area_meta"],
                                 "osm_veg_records 消费前")
        else:
            _gov.validate_carried(areas, org_meta["area_meta"],
                                  "osm_veg_records 消费前")
    osm_veg_records = _gen.osm_veg_records(areas,
                                           org_meta["area_meta"])
    # 植被知识库裁决（v6.37，Workstream B）：按 SCHEMA 查
    # 询契约给每个林冠面组装语境查库——实勘样本覆盖（最
    # 新层）/ 先验与结构定级双证据定案 / 冲突与库门未过
    # 立项。裁决后重建 canopy_draw（覆盖可能改判 kind）。
    _veg_stats, _veg_extra_items = {}, []
    try:
        # 建成区语境补强（v6.40，Camosun 复拆 §2）：OSM 无
        # landuse 面的住宅区（Camosun 东侧仅 5 个住宅面要
        # 素）建成区并集为空、语境误判郊野，花园冠层洗绿
        # 整片街区——按建筑密度（100 m 格 ≥8 栋，与推断住
        # 宅同阈值）生成语境格面，仅作语境、永不渲染。
        _built_ctx = []
        if len(buildings) >= 50:
            try:
                from collections import Counter as _CtrB
                from shapely.geometry import box as _bbox2
                _cells = _CtrB()
                for _b in buildings:
                    _c = _b.centroid
                    _cells[(math.floor(_c.x / 100.0),
                            math.floor(_c.y / 100.0))] += 1
                _built_ctx = [_bbox2(i * 100.0, j * 100.0,
                                     (i + 1) * 100.0,
                                     (j + 1) * 100.0)
                              for (i, j), _n in _cells.items()
                              if _n >= 8]
            except Exception:
                _built_ctx = []
        _veg_stats, _veg_extra_items = _gen.apply_vegdb(
            canopy_records, osm_veg_records, areas, proj,
            [cs for _h, cs in roads],
            extra_built_polys=_res_ctx + _built_ctx)
        if _veg_stats.get("db_available"):
            canopy_draw = [(r["kind"], r["poly"])
                           for r in canopy_records]
            # 先验点火率（v6.39 §一/任务项 1）：键名与
            # generalisation.apply_vegdb 的 stats 定义对齐
            # （ignition_rate / ignition / context_counts
            # 均由该函数写入）；缺键时不追加、不报错。
            _ign_txt = ""
            if _veg_stats.get("ignition_rate") is not None:
                _ign_txt = (f"、先验点火率 "
                            f"{_veg_stats['ignition_rate']:.0%}"
                            f"（点火 {_veg_stats.get('ignition', 0)}"
                            f"/{_veg_stats['stands']} 面）")
            _gov.PROCS.set(
                "vegetation_db", "changed",
                f"裁决 {_veg_stats['stands']} 面")
            print(f"  综合：植被库裁决 {_veg_stats['stands']} 面"
                  f"{_ign_txt}"
                  f"——先验一致 {_veg_stats['settled']}（同源"
                  f"单证据 {_veg_stats.get('single_source', 0)}，"
                  f"按 22:52 规则入清单待确认）、实勘覆盖（金"
                  f"样本 {_veg_stats['field_gold']}/总判定 "
                  f"{_veg_stats['field_batch']}）、冲突立项 "
                  f"{_veg_stats['conflicts']}、库门未过 "
                  f"{_veg_stats['gate_failures']}、默认白不立项 "
                  f"{_veg_stats['white_no_match']}、判白灌木矛盾 "
                  f"{_veg_stats.get('white_shrub_conflict', 0)}、"
                  f"OSM 默认白冲突 {_veg_stats['osm_conflicts']}")
        else:
            print("  综合：植被库不可用（vegetation.db 未找到），"
                  "林冠面按旧口径全量立项")
            _gov.PROCS.set(
                "vegetation_db", "degraded",
                "vegetation.db 未找到（可选依赖缺席，已公告），"
                "林冠面按旧口径全量立项")
    except Exception as _e:
        print(f"  综合：植被库裁决跳过（{_e}），林冠面按旧口径"
              f"全量立项")
        _gov.PROCS.set("vegetation_db", "failed", str(_e))
    # 冠层面矢量综合（v6.40）：栅格阶梯边 → 保形平滑曲线
    # （抽稀去阶梯＋轻平滑，漂移 ≤0.3 mm 纸面、面积 ≤3%）。
    if canopy_records:
        try:
            _sm = _gen.smooth_canopy_faces(canopy_records,
                                           scale / 1000.0)
            if _sm["faces"]:
                canopy_draw = [(r["kind"], r["poly"])
                               for r in canopy_records]
                print(f"  综合：冠层面边界平滑 {_sm['faces']} 面"
                      "（栅格阶梯边→平滑曲线，漂移受控，v6.40）")
        except Exception as _e:
            print(f"  综合：冠层面平滑跳过（{_e}）")
    # 点云低带裁决（v6.42，体系 v1.6 的 L3 层）：原始点云的
    # 0.3–2 m 身体带回波是比冠层结构更接近目标变量的实测——
    # 有点云覆盖时按 City 2022 复跑定值裁决：410 候选检出
    # （只立项）、无先验面的默认级由林分低带占用落档、地面
    # 回波门把关。无覆盖时整段跳过，行为与 v6.41 一致。
    _lb_grid, _lb_stats, _lb_cands = None, None, []

    def _d_idx(_e, _n, _arr):
        # 3 m 格索引（审计 P-4，2026-11-20）：半幅/步长
        # 一律取网格对象自身属性、边界取数组 shape——
        # 禁止在消费端写死 645.0/3.0/430（那是当前随包
        # npz 的构建参数，换锚点/尺寸即静默错位）。
        _di = int((_e + _lb_grid.d_half) / _lb_grid.d_step)
        _dj = int((_lb_grid.d_half - _n) / _lb_grid.d_step)
        if 0 <= _dj < _arr.shape[0] and 0 <= _di < _arr.shape[1]:
            return _dj, _di
        return None

    def _grid_mean(_arr, _poly):
        # 面内 3 m 格场均值（格心落面内者；审计 M-2：
        # 闭合冠层守卫按面内密度均值判，不取质心一格）。
        try:
            from shapely.geometry import Point as _GPt
            _cs4 = [_lb_grid.to_en(_x, _y) for _x, _y in (
                (_poly.bounds[0], _poly.bounds[1]),
                (_poly.bounds[0], _poly.bounds[3]),
                (_poly.bounds[2], _poly.bounds[1]),
                (_poly.bounds[2], _poly.bounds[3]))]
            _es = [_c[0] for _c in _cs4]
            _ns = [_c[1] for _c in _cs4]
            _st = _lb_grid.d_step
            _dh = _lb_grid.d_half
            _i0 = max(0, int((min(_es) + _dh) / _st))
            _i1 = min(_arr.shape[1] - 1,
                      int((max(_es) + _dh) / _st))
            _j0 = max(0, int((_dh - max(_ns)) / _st))
            _j1 = min(_arr.shape[0] - 1,
                      int((_dh - min(_ns)) / _st))
            _vals = []
            for _j in range(_j0, _j1 + 1):
                for _i in range(_i0, _i1 + 1):
                    _e = -_dh + (_i + 0.5) * _st
                    _n = _dh - (_j + 0.5) * _st
                    _x, _y = _lb_grid.to_xy(_e, _n)
                    if _poly.contains(_GPt(_x, _y)):
                        _v = float(_arr[_j, _i])
                        if _v > -900.0:
                            _vals.append(_v)
            if _vals:
                return sum(_vals) / len(_vals)
            _ce = _poly.representative_point()
            _ee, _nn = _lb_grid.to_en(_ce.x, _ce.y)
            _ix = _d_idx(_ee, _nn, _arr)
            if _ix is not None:
                _v = float(_arr[_ix[0], _ix[1]])
                return _v if _v > -900.0 else None
        except Exception:
            pass
        return None
    _wild = False   # 帧级体制默认（低带块内按林冠占比改判）
    _pads = []   # 路径尽头平盘（观景平台类，综合判断落图，转实勘项）
    _fringe405 = []   # 林缘补白面（405，综合判断落图，转实勘项）
    # 低带块前的林分本体并集（块内多道挖除工序后还原用）
    _orig_veg_u = None
    _demoted_polys = []   # 地面降格面（还原须避开：判过的草坪不复活）
    _demoted_u = None
    try:
        from shapely.ops import unary_union as _uu_ov
        _ov = [_p for _k, _p in areas
               if _k in ("forest", "veg_slow", "veg_walk",
                         "veg_fight", "under_slow",
                         "under_fight")]
        if _ov:
            _orig_veg_u = _uu_ov(_ov)
    except Exception:
        _orig_veg_u = None
    if canopy_records:
        try:
            import lidar_lowband as _lbm
            _lb_grid, _lb_err = _lbm.load_grid(proj, half_w, half_h)
            # 治理 G3：低带数据缺席必须可见。随包边车锚点覆盖
            # 本图框（<1000 m）而格未加载＝必需依赖损坏（v6.42
            # –v6.51 静默降级事故类），响亮失败；无锚点覆盖＝
            # 数据缺席降级，公告＋登记，不静默。
            if _lb_grid is not None:
                _gov.PROCS.set(
                    "lidar_lowband", "changed",
                    "低带格已加载，参与定级/簇化")
            else:
                _anchor_hit = None
                try:
                    import json as _json_lb
                    for _base_lb in (
                            Path(__file__).resolve().parent,
                            Path.cwd()):
                        _dd_lb = _base_lb / "lidar_data"
                        if not _dd_lb.is_dir():
                            continue
                        for _sj in sorted(
                                _dd_lb.glob("*.npz.json")):
                            _meta_lb = _json_lb.loads(
                                _sj.read_text(
                                    encoding="utf-8"))
                            _d_lb = math.hypot(
                                (_meta_lb["lon0"] - proj.lon0)
                                * proj.kx,
                                (_meta_lb["lat0"] - proj.lat0)
                                * proj.ky)
                            if _d_lb < 1000.0:
                                _anchor_hit = (
                                    _sj.name, _d_lb,
                                    _sj.with_suffix(
                                        "").exists())
                                break
                        if _anchor_hit:
                            break
                except Exception:
                    _anchor_hit = None
                if _anchor_hit:
                    raise SystemExit(
                        f"  综合：⚠⚠ 低带必需依赖损坏：随包边车 "
                        f"{_anchor_hit[0]} 锚点距帧心 "
                        f"{_anchor_hit[1]:.0f} m（覆盖本图框），"
                        f"但预计算格未加载（{_lb_err}）——"
                        f"拒绝静默降级出图（治理 G3）")
                _gov.PROCS.set(
                    "lidar_lowband", "degraded",
                    f"本图框无低带锚点覆盖：{_lb_err}；定级按"
                    f"无低带口径（数据缺席，已公告）")
                print(f"  综合：⚠ 低带数据缺席（本图框无覆盖）："
                      f"{_lb_err}——定级按无低带口径，此为数据"
                      f"缺席而非「无对象」（治理 G3）")
            if _lb_grid is not None:
                _lb_stats, _lb_cands = _lbm.apply_lowband(
                    canopy_records, _lb_grid)
                # v6.44 簇化（QE 红圈 R1–R3）：定级后按实测
                # 信号把林分切成簇、簇间留隙、贴路留通过带。
                # 帧级体制：林分总面积 ≥35% 帧面积 → 郊野
                # 帧（簇化走郊野口径，见 carve_clumps）
                _veg_area = sum(_r["poly"].area
                                for _r in canopy_records)
                _wild = _veg_area >= 0.35 * 4 * half_w * half_h
                _cv_stats, _cv_foot = _lbm.carve_clumps(
                    canopy_records, _lb_grid,
                    [cs for _h, cs in roads], wildland=_wild)
                if _cv_stats["clumped"] or _cv_stats["dissolved"]:
                    print(f"  综合：植被簇化 {_cv_stats['clumped']}"
                          f" 林分 → {_cv_stats['clumps']} 簇"
                          f"、实测开阔面撤销 "
                          f"{_cv_stats['dissolved']} 处"
                          "（簇间留隙、贴路通过带，v6.44）")
                if _cv_foot:
                    # 簇间空隙必须露底图开阔地：把 areas 层
                    # 的旧 OSM 植被面在被切/撤销林分的足迹
                    # 内挖除（否则旧层白填从空隙透出）。
                    try:
                        from shapely.ops import \
                            unary_union as _uu_cv
                        _foot_u = _uu_cv(_cv_foot)
                        _new_areas, _n_mask = [], 0
                        _new_metas = []
                        _sync_cv = (os.environ.get(
                            "ORIMAP_GOV_META_SYNC", "1") != "0")
                        for _ci, (_k, _p) in enumerate(areas):
                            _m = (org_meta["area_meta"][_ci]
                                  if _ci < len(
                                      org_meta["area_meta"])
                                  else None)
                            if _k in ("forest", "veg_slow",
                                      "veg_walk", "veg_fight") \
                                    and _p.intersects(_foot_u):
                                _n_mask += 1
                                for _q in _gen._polygonal_parts(
                                        _p.difference(_foot_u)):
                                    if _q.area >= 25.0:
                                        _new_areas.append((_k, _q))
                                        _new_metas.append(
                                            dict(_m) if isinstance(
                                                _m, dict) else _m)
                            else:
                                _new_areas.append((_k, _p))
                                _new_metas.append(_m)
                        areas = _new_areas
                        if _sync_cv:
                            # 治理 G1：挖除同步携带 meta 并
                            # restamp（切形保 _fid、刷新 _fp）
                            org_meta["area_meta"] = _new_metas
                            _gov.stamp_pairs(
                                areas, org_meta["area_meta"],
                                prefix="cv")
                        print(f"  综合：旧植被面足迹挖除 "
                              f"{_n_mask} 面（簇间露底图）")
                    except Exception as _e:
                        print(f"  综合：旧植被面挖除跳过（{_e}）")
                if style == "sprint":
                    # areas 层旧 OSM 植被面同受实测约束：转
                    # 伪记录走同一簇化/撤销口径（R1/R2）。
                    # 16,606 m² 的 wood 大面若不过此关，簇间
                    # 空隙仍被旧层白填（NE 坡实测教训）。体
                    # 制从 _wild（帧级林冠占比）：公园帧低带
                    # 定存在、可撤销；郊野帧冠层∪低带、簇下
                    # 垫底、不撤销（KEW 实测教训）。
                    _veg_kinds = ("forest", "veg_slow",
                                  "veg_walk", "veg_fight")
                    _pseudo = [{"kind": _k, "poly": _p,
                                "source": "canopy",
                                "lb_status": "ok",
                                "context": "郊野" if _wild
                                else "公园",
                                "evidence": "OSM 植被面（旧层）"}
                               for _k, _p in areas
                               if _k in _veg_kinds]
                    if _pseudo:
                        _lg_stats, _lg_foot = _lbm.carve_clumps(
                            _pseudo, _lb_grid,
                            [cs for _h, cs in roads],
                            wildland=_wild)
                        # areas 层不变式是单 Polygon（簇化可
                        # 产出 MultiPolygon/GC，须拆平、弃碎
                        # 屑——KEW 实测崩溃教训）
                        _kept = []
                        for _r in _pseudo:
                            for _q in _gen._polygonal_parts(
                                    _r["poly"]):
                                if _q.area >= 25.0:
                                    _kept.append((_r["kind"], _q))
                        areas = [(_k, _p) for _k, _p in areas
                                 if _k not in _veg_kinds] + _kept
                        if _lg_stats["clumped"] \
                                or _lg_stats["dissolved"]:
                            print(f"  综合：旧植被面实测化 "
                                  f"{_lg_stats['clumped']} 面 → "
                                  f"{_lg_stats['clumps']} 簇、"
                                  f"撤销 "
                                  f"{_lg_stats['dissolved']} 面")
                # 实测开阔回切（v6.54 临摹三轮，Lijian 红
                # 圈）：公园帧冠层绿面按 9 m 格份额回切，
                # 决定性开阔处露底成斑块（成图口径）。
                # 郊野帧不启用（闭合林冠下低带空是遮蔽）。
                # areas 旧层用回切足迹挖除（同簇化足迹
                # 口径），防空隙透出旧绿。
                if style == "sprint" and not _wild:
                    _er_stats, _er_foot = \
                        _lbm.erode_open_parts(canopy_records,
                                              _lb_grid)
                    if _er_foot:
                        try:
                            from shapely.ops import \
                                unary_union as _uu_er
                            _er_u = _uu_er(_er_foot)
                            _orig_er = [_p for _k, _p in areas
                                        if _k in ("forest",
                                                  "veg_slow",
                                                  "veg_walk")]
                            _na = []
                            for _k, _p in areas:
                                if _k in ("forest",
                                          "veg_slow",
                                          "veg_walk") \
                                        and _p.intersects(
                                            _er_u):
                                    for _q in \
                                            _gen._polygonal_parts(
                                                _p.difference(
                                                    _er_u)):
                                        if _q.area >= 25.0:
                                            _na.append((_k, _q))
                                else:
                                    _na.append((_k, _p))
                            areas = _na
                            # 挖除留白（综合判断，2026-11
                            # -19）：回切足迹落在 OSM 林面
                            # 内的部分，地面是林床空地——
                            # 还原 405 白，不露公园黄；足
                            # 迹在真草坪上的部分照旧露底。
                            try:
                                _rem_u = _er_u.intersection(
                                    _uu_er(_orig_er))
                                _nr_er = 0
                                for _q in \
                                        _gen._polygonal_parts(
                                            _rem_u):
                                    if _q.area >= 200.0:
                                        areas.append(
                                            ("forest", _q))
                                        org_meta["area_meta"] \
                                            .append({
                                                "evidence":
                                                    "回切留白"
                                                    "（林面内足"
                                                    "迹还原 "
                                                    "405，综合"
                                                    "判断）",
                                                "confidence":
                                                    "medium",
                                                "key":
                                                    "erode_rem"
                                                    "ainder_405"})
                                        _nr_er += 1
                                if _nr_er:
                                    print(f"  综合：回切留白 "
                                          f"{_nr_er} 面（林面内"
                                          f"足迹还原 405）")
                            except Exception:
                                pass
                        except Exception:
                            pass
                    if _er_stats["cut"] or \
                            _er_stats["dropped"]:
                        print(f"  综合：实测开阔回切 "
                              f"{_er_stats['cut']} 面、整面撤销 "
                              f"{_er_stats['dropped']} 面、切除 "
                              f"{_er_stats['removed_m2']:.0f} m²"
                              "（成图斑块口径，v6.54）")
                # 冠层密度分斑（临摹三轮，2026-11-19）：
                # 回切解决「实测开阔处露底」；分斑解决
                # 「有信号的整片绿按树群拆开」——斑块边
                # 界跟点云冠层密度鞍部走，间隙有低带信
                # 号的自成斑块、无信号的露底。areas 旧
                # 层同口径挖除足迹，防透出旧绿。
                if style == "sprint" and not _wild:
                    _sp_stats, _sp_foot = \
                        _lbm.split_by_canopy(canopy_records,
                                             _lb_grid)
                    if _sp_foot:
                        try:
                            from shapely.ops import \
                                unary_union as _uu_sp
                            _sp_u = _uu_sp(_sp_foot)
                            _orig_sp = [_p for _k, _p in areas
                                        if _k in ("forest",
                                                  "veg_slow",
                                                  "veg_walk")]
                            _na = []
                            for _k, _p in areas:
                                if _k in ("forest",
                                          "veg_slow",
                                          "veg_walk") \
                                        and _p.intersects(
                                            _sp_u):
                                    for _q in \
                                            _gen._polygonal_parts(
                                                _p.difference(
                                                    _sp_u)):
                                        if _q.area >= 25.0:
                                            _na.append((_k, _q))
                                else:
                                    _na.append((_k, _p))
                            areas = _na
                            # 分斑留白（综合判断，同回切
                            # 留白）：分斑间隙落在 OSM 林
                            # 面内的部分还原 405。
                            try:
                                _rem_u2 = _sp_u.intersection(
                                    _uu_sp(_orig_sp))
                                _nr_sp = 0
                                for _q in \
                                        _gen._polygonal_parts(
                                            _rem_u2):
                                    if _q.area >= 200.0:
                                        areas.append(
                                            ("forest", _q))
                                        org_meta["area_meta"] \
                                            .append({
                                                "evidence":
                                                    "分斑留白"
                                                    "（林面内间"
                                                    "隙还原 "
                                                    "405，综合"
                                                    "判断）",
                                                "confidence":
                                                    "medium",
                                                "key":
                                                    "split_rem"
                                                    "ainder_405"})
                                        _nr_sp += 1
                                if _nr_sp:
                                    print(f"  综合：分斑留白 "
                                          f"{_nr_sp} 面（林面内"
                                          f"间隙还原 405）")
                            except Exception:
                                pass
                        except Exception:
                            pass
                    if _sp_stats["split"] or \
                            _sp_stats["dropped"]:
                        print(f"  综合：冠层分斑 "
                              f"{_sp_stats['split']} 面、整面撤销 "
                              f"{_sp_stats['dropped']} 面、间隙保留 "
                              f"{_sp_stats['gap_kept']} 块、切除 "
                              f"{_sp_stats['removed_m2']:.0f} m²"
                              "（树群斑块口径，临摹三轮）")
                # 陡岸密植通则（v6.52 临摹）：坡面连续冠层
                # 面（≤406）至少 408——冠层记录与 areas 旧
                # 层植被面同受此则（QE 停车场南缘带实证）。
                if os.environ.get("ORIMAP_BANK_DEBUG"):
                    for _k, _p in areas:
                        _c = _p.centroid
                        if -40 < _c.x < 200 and -260 < _c.y < -80:
                            print(f"    [areas-box] ({_c.x:+.0f},"
                                  f"{_c.y:+.0f}) kind={_k} "
                                  f"area={_p.area:.0f}")
                    for _r in canopy_records:
                        _c = _r["poly"].centroid
                        if -40 < _c.x < 200 and -260 < _c.y < -80:
                            print(f"    [canopy-box] ({_c.x:+.0f},"
                                  f"{_c.y:+.0f}) "
                                  f"kind={_r['kind']} "
                                  f"area={_r['poly'].area:.0f}")
                _bk = _lbm.apply_bank_rule(canopy_records,
                                           _lb_grid)
                if style == "sprint":
                    _veg_kinds_bk = ("forest", "veg_slow",
                                     "veg_walk", "veg_fight")
                    _bk_rec = [{"kind": _k, "poly": _p,
                                "evidence": ""}
                               for _k, _p in areas
                               if _k in _veg_kinds_bk]
                    _bk2 = _lbm.apply_bank_rule(_bk_rec,
                                                _lb_grid)
                    if _bk2["upgraded"]:
                        _up = {(id(_r["poly"])): _r["kind"]
                               for _r in _bk_rec}
                        areas = [(_up.get(id(_p), _k), _p)
                                 for _k, _p in areas]
                        _bk["upgraded"] += _bk2["upgraded"]
                if _bk["upgraded"]:
                    print(f"  综合：陡岸密植通则升档 "
                          f"{_bk['upgraded']} 面 → 408"
                          "（坡面＋冠层证据，v6.52）")
                # 崖下带下限·DTM 坡折通道（r102）：坡折芯
                # ＋坡脚裙成域，对域内已有植被面设 ≥408
                # 下限（诊断与口径见 lidar_lowband 注释）。
                # 生成通道只补空白、bank 通则有冠层门——
                # 坡脚裙上的已有面此前无通道可达（QE 停
                # 车场南带西段实证）。位置则不分场地：
                # canopy 记录与 areas 植被面同受此则；实
                # 勘定级面不动（L4 优先）。
                try:
                    _ff = _lbm.cliff_foot_floor_faces(
                        _lb_grid)
                    if _ff:
                        # 保护域：实勘裁决盘（r78 表）＋探
                        # 针点 15 m 缓冲——L4/校准面不被
                        # 位置推断改动（r102 教训）。
                        from shapely.geometry import \
                            Point as _Pt_cf1
                        _cf_prot = [
                            _Pt_cf1(-99.0, 24.0).buffer(
                                20.0),
                            _Pt_cf1(-258.0, -65.0).buffer(
                                18.0)]
                        _cf_prot += [
                            _Pt_cf1(_qx, _qy).buffer(15.0)
                            for _qx, _qy in (
                                (-73.0, 48.0),
                                (-246.0, 46.0),
                                (-263.0, -85.0),
                                (-149.0, -145.0),
                                (-58.0, -201.0))]
                        _ff_add, _ff_st = \
                            _lbm.apply_cliff_foot_floor(
                                canopy_records, _ff,
                                _cf_prot,
                                dense_polys=getattr(
                                    _lb_grid,
                                    "_cf_core_dense",
                                    None),
                                complex_polys=getattr(
                                    _lb_grid,
                                    "_cf_complex",
                                    None))
                        if _ff_add:
                            canopy_records.extend(_ff_add)
                        _veg_ff = ("forest", "veg_slow",
                                   "veg_walk", "veg_fight",
                                   "under_slow",
                                   "under_fight")
                        _ff_rec = [{"kind": _k, "poly": _p,
                                    "evidence": ""}
                                   for _k, _p in areas
                                   if _k in _veg_ff]
                        _ff_add2, _ff_st2 = \
                            _lbm.apply_cliff_foot_floor(
                                _ff_rec, _ff, _cf_prot,
                                dense_polys=getattr(
                                    _lb_grid,
                                    "_cf_core_dense",
                                    None),
                                complex_polys=getattr(
                                    _lb_grid,
                                    "_cf_complex",
                                    None))
                        if _ff_st2["converted"] or \
                                _ff_st2["split"]:
                            _kept = [(_k, _p)
                                     for _k, _p in areas
                                     if _k not in _veg_ff]
                            areas = _kept + \
                                [(_r["kind"], _r["poly"])
                                 for _r in _ff_rec] + \
                                [(_r["kind"], _r["poly"])
                                 for _r in _ff_add2]
                            for _r in _ff_add2:
                                org_meta["area_meta"].append({
                                    "evidence":
                                        "崖下带下限切分"
                                        "（DTM 坡折坡脚，"
                                        "r102）",
                                    "confidence": "high",
                                    "key":
                                        "cliff_foot_floor"})
                        _ff_n = (_ff_st["converted"]
                                 + _ff_st["split"]
                                 + _ff_st2["converted"]
                                 + _ff_st2["split"])
                        if _ff_n:
                            print(f"  综合：崖下带下限（DTM "
                                  f"坡折坡脚）命中 {_ff_n} "
                                  f"面、下限面积 "
                                  f"{_ff_st['area'] + _ff_st2['area']:.0f}"
                                  " m² → ≥408（r102）")
                            for _hx, _hy, _hk, _ha, \
                                    _hfa in \
                                    _ff_st["hits"] + \
                                    _ff_st2["hits"]:
                                print(f"    [clifffloor] "
                                      f"({_hx:+.0f},{_hy:+.0f})"
                                      f" {_hk}→408 面 "
                                      f"{_ha:.0f} m²、下限 "
                                      f"{_hfa:.0f} m²")
                except Exception as _e:
                    print(f"  综合：崖下带下限通道跳过"
                          f"（{_e}）")
                # 树/草地面层（修复批 5，2026-11-19，
                # Lijian「植物覆盖要区别树木和草皮」）：
                # 先判地面再定植被——(a) 开阔冠层下的绿
                # 面只留本级信号斑块、余部露草皮底；
                # (b) 草地面若大半被冠层罩住，地面本体
                # 是林床不是草皮，转 405 林地（白）。
                if style == "sprint" and not _wild:
                    _sh_stats, _sh_foot = \
                        _lbm.shrink_to_grade_signal(
                            canopy_records, _lb_grid)
                    if _sh_foot:
                        try:
                            from shapely.ops import \
                                unary_union as _uu_sh
                            _sh_u = _uu_sh(
                                [f for f in _sh_foot
                                 if f is not None
                                 and not f.is_empty])
                            _na = []
                            for _k, _p in areas:
                                if _k in ("forest",
                                          "veg_slow",
                                          "veg_walk",
                                          "veg_fight") \
                                        and _p.intersects(
                                            _sh_u):
                                    for _q in \
                                            _gen._polygonal_parts(
                                                _p.difference(
                                                    _sh_u)):
                                        if _q.area >= 25.0:
                                            _na.append((_k, _q))
                                else:
                                    _na.append((_k, _p))
                            areas = _na
                        except Exception:
                            pass
                    if _sh_stats["shrunk"] or \
                            _sh_stats["dropped"]:
                        print(f"  综合：树/草地面层退绿 "
                              f"{_sh_stats['shrunk']} 面、"
                              f"整面撤销 "
                              f"{_sh_stats['dropped']} 面、"
                              f"露底 "
                              f"{_sh_stats['removed_m2']:.0f}"
                              " m²（草皮归黄、绿留信号斑块，"
                              "修复批5）")
                    # 林地地面降格（r19 复查定案，树/草
                    # 规则的地面半）：公园帧 OSM 林地面
                    # 若低带信号覆盖 <35%（406 阈），地
                    # 面本体不是林床而是草皮/维护地面
                    # ——整面降为公园草坪（401），真灌
                    # 木斑块由冠层记录按信号另画。E 坡
                    # 16,606 m² 密冠草皮坡实证（冠占
                    # 0.93 而成图绿仅 6.3%）。
                    # 连片质量保护（综合判断，2026-11
                    # -19）：降格判据（低信号→草皮）的
                    # 前提是孤立植树带（E 坡餐厅林带：
                    # 建成区内孤岛、地面为维护草皮）。
                    # 与大片天然林连成质量（≥2 ha）的
                    # 林面，林下空恰是成熟林床的本性
                    # （北/西坡成图九成白），不得降格
                    # ——按连通质量判，不按单面判。
                    _fmass = {}
                    try:
                        from shapely.ops import \
                            unary_union as _uu_dm
                        _ff = [_p for _k, _p in areas
                               if _k == "forest"]
                        if _ff:
                            _fu = _uu_dm(
                                [_p.buffer(8.0)
                                 for _p in _ff])
                            _fcomps = \
                                _gen._polygonal_parts(_fu)
                            for _p in _ff:
                                _fmass[id(_p)] = max(
                                    (sum(_q.area
                                         for _q in _ff
                                         if _q.intersects(_c))
                                     for _c in _fcomps
                                     if _p.intersects(_c)),
                                    default=0.0)
                    except Exception:
                        _fmass = {}
                    _dm_n = 0
                    _na = []
                    # 冠岛/冠盘守卫（r77，细节复查）：
                    # 降格的前提是「孤立植树带、地面为
                    # 维护草皮」；被其他植被面包围的冠
                    # 层团块面（林中空岛）与圆盘形冠团
                    # 面（bbox 填充率 ≥0.88、150–900
                    # m²）都不合前提——整面改判草坪会
                    # 在林中画出橙色圆盘（NE 坡实测 3
                    # 个 ~410–480 m² 橙盘浮在林地里，
                    # 成图同处为林地＋树点）。冠的边界
                    # 不是地面边界，不得整面转判地面
                    # 类别。
                    _oth_u = None
                    try:
                        from shapely.ops import \
                            unary_union as _uu_od
                        _oth = [_q for _k2, _q in areas
                                if _k2 in ("forest",
                                           "veg_slow",
                                           "veg_walk",
                                           "veg_fight",
                                           "under_slow",
                                           "under_fight")]
                        if _oth:
                            _oth_u = _uu_od(_oth)
                    except Exception:
                        _oth_u = None

                    def _demote_blocked(_p):
                        try:
                            _bb = _p.bounds
                            _bw = _bb[2] - _bb[0]
                            _bh = _bb[3] - _bb[1]
                            if _bw > 0 and _bh > 0 \
                                    and 150.0 <= _p.area \
                                    <= 900.0:
                                import math as _m_od
                                _fill = _p.area / (
                                    _m_od.pi / 4.0
                                    * _bw * _bh)
                                if _fill >= 0.88:
                                    return True
                            if _oth_u is not None:
                                _ring = _p.buffer(2.5) \
                                    .difference(_p)
                                if _ring.area > 1.0:
                                    _sh = _ring.intersection(
                                        _oth_u).area \
                                        / _ring.area
                                    if _sh >= 0.70:
                                        return True
                        except Exception:
                            pass
                        return False

                    # 景观块地面检验（r82，北带根治）：
                    # 整面降格被连片质量保护与冠岛守卫
                    # 挡住的林面里有一类是景观块——路网
                    # 围合的建成块内植树草坪：OSM 标
                    # wood、冠层成片，但地面浓点占比极
                    # 低。判据只认地面通过性证据、逐面
                    # 判：公园语境下林面浓点占比均值
                    # <0.12 → 按场拆分（见循环首支）。
                    # QE 实测分离干净：北带木面 0.097
                    # 在门下；真林分西坡 0.396、东树林
                    # 0.152、东南林 0.212–0.541 全在门
                    # 上。首版曾按连通块均值判，块内混
                    # 有灌木林地时均值被稀释（块面均值
                    # 0.19）而不触发——逐面判为准。
                    _land_ids = set()
                    _share1 = None
                    try:
                        if not _wild:
                            from scipy import ndimage \
                                as _ndi_lb
                            from shapely.geometry import \
                                Point as _Pt_lb
                            from shapely.ops import \
                                unary_union as _uu_lb
                            _share1 = _ndi_lb.uniform_filter(
                                (_lb_grid.band_c3 > 0.28)
                                .astype(float),
                                size=27, mode="nearest")
                            _gh_lb = _lb_grid.g_half

                            def _share_at(_x, _y):
                                _e, _n = _lb_grid.to_en(
                                    _x, _y)
                                _gi = int(_e + _gh_lb)
                                _gj = int(_gh_lb - _n)
                                if 0 <= _gj < _share1.shape[0] \
                                        and 0 <= _gi \
                                        < _share1.shape[1]:
                                    return float(
                                        _share1[_gj, _gi])
                                return 0.0

                            def _face_share_mean(_p):
                                _vals = []
                                _bx = _p.bounds
                                _xx = _bx[0] + 4.5
                                while _xx < _bx[2]:
                                    _yy = _bx[1] + 4.5
                                    while _yy < _bx[3]:
                                        if _p.contains(
                                                _Pt_lb(_xx,
                                                       _yy)):
                                            _vals.append(
                                                _share_at(
                                                    _xx, _yy))
                                        _yy += 9.0
                                    _xx += 9.0
                                if _vals:
                                    return sum(_vals) \
                                        / len(_vals)
                                return None

                            _cv = [(_k2, _p2)
                                   for _k2, _p2 in areas
                                   if _k2 in ("forest",
                                              "veg_slow",
                                              "veg_walk")
                                   and _p2.area >= 400.0]
                            for _k2, _p2 in _cv:
                                _sm = _face_share_mean(_p2)
                                if _sm is not None \
                                        and _sm < 0.12:
                                    _land_ids.add(id(_p2))
                            if os.environ.get(
                                    "ORIMAP_DEBUG_FACES"):
                                print(f"  [景观调试] 候选面 "
                                      f"{len(_cv)}、命中 "
                                      f"{len(_land_ids)}")
                                for _k2, _p2 in _cv:
                                    if _p2.area >= 800.0:
                                        print(
                                            f"  [景观调试] "
                                            f"{_k2} "
                                            f"{_p2.area:.0f} m² "
                                            f"share="
                                            f"{_face_share_mean(_p2)}")
                    except Exception as _lbe:
                        if os.environ.get(
                                "ORIMAP_DEBUG_FACES"):
                            print(f"  [景观调试] 异常 "
                                  f"{_lbe!r}")
                        _land_ids = set()
                        _share1 = None

                    _r112_watch(areas, "降格前")
                    for _k, _p in areas:
                        if id(_p) in _land_ids \
                                and _share1 is not None:
                            # 景观块拆分降格（r82）：浓
                            # 点 >0.30 部分留原级成簇，
                            # 其余降 park 并入 _demoted
                            # （压过本体还原/垫底）；圆
                            # 盘冠团面不整面转判，跳过
                            # 本支走常规分支。
                            _done_lb = False
                            try:
                                import math as _m_lb
                                _bb = _p.bounds
                                _bw = _bb[2] - _bb[0]
                                _bh = _bb[3] - _bb[1]
                                _disc = (
                                    150.0 <= _p.area <= 900.0
                                    and _bw > 0 and _bh > 0
                                    and _p.area
                                    / (_m_lb.pi / 4.0
                                       * _bw * _bh) >= 0.88)
                                if not _disc:
                                    from shapely.geometry \
                                        import box as _box_lb
                                    _cells = []
                                    _xx = _bb[0] + 1.5
                                    while _xx < _bb[2]:
                                        _yy = _bb[1] + 1.5
                                        while _yy < _bb[3]:
                                            if _share_at(
                                                    _xx, _yy) \
                                                    > 0.30:
                                                _cells.append(
                                                    _box_lb(
                                                        _xx - 1.5,
                                                        _yy - 1.5,
                                                        _xx + 1.5,
                                                        _yy + 1.5))
                                            _yy += 3.0
                                        _xx += 3.0
                                    _hi_keep = []
                                    if _cells:
                                        _hi = _p.intersection(
                                            _uu_lb(_cells))
                                        for _q in _gen \
                                                ._polygonal_parts(
                                                    _hi):
                                            if _q.area >= 120.0:
                                                _hi_keep.append(
                                                    _q)
                                    if _hi_keep:
                                        _lo = _p.difference(
                                            _uu_lb(_hi_keep))
                                    else:
                                        _lo = _p
                                    for _q in _hi_keep:
                                        _na.append((_k, _q))
                                    for _q in _gen \
                                            ._polygonal_parts(
                                                _lo):
                                        if _q.area >= 120.0:
                                            _na.append(
                                                ("park", _q))
                                            _demoted_polys \
                                                .append(_q)
                                        else:
                                            _na.append(
                                                (_k, _q))
                                    _dm_n += 1
                                    _done_lb = True
                            except Exception:
                                _done_lb = False
                            if _done_lb:
                                continue
                        if _k == "forest" \
                                and _p.area >= 400.0 \
                                and _fmass.get(id(_p), 0.0) \
                                < 20000.0 \
                                and not _demote_blocked(_p):
                            _cov = _lbm.signal_coverage(
                                _lb_grid, _p,
                                _lbm.LADDER_406)
                            if _cov is not None \
                                    and _cov < 0.35:
                                _na.append(("park", _p))
                                _demoted_polys.append(_p)
                                _dm_n += 1
                                continue
                        # 降格扩展（r65）：冠层分斑出的
                        # veg 席若同样低信号且不锚 OSM
                        # 林面，是「按冠层密度判级盖住草
                        # 坪」的同类病（北带 4,274 m²
                        # veg_slow 席：地面浓点占比
                        # 0.01–0.07、纯草坪种树）——同
                        # 降草坪。门更严：cov<0.20＋未
                        # 锚（与原始林面交集 <30%）；
                        # 锚定面（西坡/树林写回席）不
                        # 受影响。
                        if _k in ("veg_slow", "veg_walk") \
                                and _p.area >= 400.0 \
                                and not _demote_blocked(_p):
                            _anc = 1.0
                            try:
                                if "_orig_veg_u" in dir() \
                                        and _orig_veg_u \
                                        is not None:
                                    _anc = _p.intersection(
                                        _orig_veg_u).area \
                                        / _p.area
                            except Exception:
                                _anc = 1.0
                            if _anc < 0.30:
                                _cov = _lbm \
                                    .signal_coverage(
                                        _lb_grid, _p,
                                        _lbm.LADDER_406)
                                if _cov is not None \
                                        and _cov < 0.20:
                                    _na.append(
                                        ("park", _p))
                                    _demoted_polys.append(
                                        _p)
                                    _dm_n += 1
                                    continue
                        _na.append((_k, _p))
                    if _dm_n:
                        areas = _na
                        try:
                            _demoted_u = _uu_dm(
                                _demoted_polys)
                        except Exception:
                            _demoted_u = None
                        print(f"  综合：林地地面降格 "
                              f"{_dm_n} 面 → 草坪"
                              "（低带信号覆盖 <35%，地面"
                              "非林床，修复批5 定案）")
                    _r112_watch(areas, "降格后")
                    # 退绿·areas 层（r17 复查补正，2026-11
                    # -19）：E 坡绿席子是 OSM 植被面、在
                    # areas 层而非 canopy_records——首版
                    # 只收冠层记录故零命中。同口径转伪记
                    # 录再收一遍、写回 areas（单 Polygon
                    # 不变式，同旧植被面实测化口径）。
                    _pseudo2 = [{"kind": _k, "poly": _p,
                                 "source": "canopy",
                                 "lb_status": "ok",
                                 "evidence":
                                     "OSM 植被面（旧层）"}
                                for _k, _p in areas
                                if _k in ("veg_slow",
                                          "veg_walk",
                                          "veg_fight")]
                    if _pseudo2:
                        _orig2 = [(_k, _p)
                                  for _k, _p in areas
                                  if _k in ("veg_slow",
                                            "veg_walk",
                                            "veg_fight")]
                        _sh2_stats, _sh2_foot = \
                            _lbm.shrink_to_grade_signal(
                                _pseudo2, _lb_grid)
                        if _sh2_stats["shrunk"] or \
                                _sh2_stats["dropped"]:
                            _kept = []
                            for _r in _pseudo2:
                                for _q in \
                                        _gen._polygonal_parts(
                                            _r["poly"]):
                                    if _q.area >= 25.0:
                                        _kept.append(
                                            (_r["kind"], _q))
                            areas = [
                                (_k, _p) for _k, _p in areas
                                if _k not in ("veg_slow",
                                              "veg_walk",
                                              "veg_fight")] \
                                + _kept
                            print(f"  综合：树/草地面层退绿"
                                  f"（areas 层） "
                                  f"{_sh2_stats['shrunk']} 面、"
                                  f"整面撤销 "
                                  f"{_sh2_stats['dropped']} 面、"
                                  f"露底 "
                                  f"{_sh2_stats['removed_m2']:.0f}"
                                  " m²（修复批5 补正）")
                            # 退绿留白（综合判断，2026-11
                            # -19）：收缩删掉的「无信号余
                            # 部」对 OSM 林地面不是没有林
                            # ——林分本体由林界定、无灌木
                            # 信号恰是林下空：余部 ≥200
                            # m² 还原为 405 白，不再露公
                            # 园黄（西坡成图九成白而我方
                            # 满坡黄的根源）。草坪上的冠
                            # 层团块不在 areas 林面内，不
                            # 受影响。
                            try:
                                from shapely.ops import \
                                    unary_union as _uu_rm
                                _kept_u = _uu_rm(
                                    [_p for _k2, _p in areas
                                     if _k2 in ("veg_slow",
                                                "veg_walk",
                                                "veg_fight")])
                                _orig_u = _uu_rm(
                                    [_p for _k2, _p in _orig2])
                                _rem = _orig_u.difference(
                                    _kept_u)
                                _blk2 = [_p for _k2, _p
                                         in areas
                                         if _k2 in ("water",
                                                    "paved",
                                                    "roof",
                                                    "garden",
                                                    "flowerbed")]
                                _blk2 += list(buildings)
                                if _blk2:
                                    _rem = _rem.difference(
                                        _uu_rm(_blk2))
                                _n_rem = 0
                                for _q in \
                                        _gen._polygonal_parts(
                                            _rem):
                                    if _q.area >= 200.0:
                                        areas.append(
                                            ("forest", _q))
                                        org_meta["area_meta"] \
                                            .append({
                                                "evidence":
                                                    "退绿留白"
                                                    "（林分余部"
                                                    "还原 405，"
                                                    "综合判断）",
                                                "confidence":
                                                    "medium",
                                                "key":
                                                    "shrink_rem"
                                                    "ainder_405"})
                                        _n_rem += 1
                                if _n_rem:
                                    print(f"  综合：退绿留白 "
                                          f"{_n_rem} 面（林分余"
                                          f"部还原 405，综合"
                                          f"判断）")
                            except Exception as _re:
                                print(f"  综合：退绿留白跳过"
                                      f"（{_re}）")
                    _lf_n = 0
                    _na = []
                    # 围合守卫（r16 复查修正）：冠层占比单
                    # 判据把土丘顶/东坡的维护草坪（冠大而
                    # 地面是草皮）误翻成林——加语境条件：
                    # 面周 15 m 环带须 ≥60% 被林地/植被
                    #面包围（真林缘草地才翻），开阔草坪
                    # 系统内的面不翻。
                    try:
                        from shapely.ops import \
                            unary_union as _uu_wd
                        _wd = [_p2 for _k2, _p2 in areas
                               if _k2 in ("forest",
                                          "veg_slow",
                                          "veg_walk",
                                          "veg_fight")]
                        _wd += [_r["poly"]
                                for _r in canopy_records]
                        _wood_u = _uu_wd(_wd) if _wd else None
                    except Exception:
                        _wood_u = None
                    for _k, _p in areas:
                        if _k in ("park", "open") \
                                and _p.area >= 400.0:
                            _cf = _lbm.canopy_fraction(
                                _lb_grid, _p)
                            if _cf is not None \
                                    and _cf >= 0.55 \
                                    and _wood_u is not None:
                                try:
                                    _ring = _p.buffer(15.0) \
                                        .difference(
                                            _p.buffer(2.0))
                                    _wf = (_ring.intersection(
                                        _wood_u).area
                                        / _ring.area) \
                                        if _ring.area > 0 \
                                        else 0.0
                                except Exception:
                                    _wf = 0.0
                                if _wf >= 0.6:
                                    _na.append(("forest",
                                                _p))
                                    _lf_n += 1
                                    continue
                        _na.append((_k, _p))
                    if _lf_n:
                        areas = _na
                        print(f"  综合：冠层下草地转林床 "
                              f"{_lf_n} 面 → 405"
                              "（地面层判定，修复批5）")
                # 陡岸密植面生成（v6.52 临摹）：岸坡＋冠层
                # 掩膜成面、只补已有植被/铺装的空白——成图
                # 的连续岸带（QE 停车场南缘）既无 OSM 面、
                # 冠层又窄到不成林冠面，只能按地形生成。
                # 郊野帧不启用（冠层口径另行）。
                if not _wild:
                    try:
                        from shapely.geometry import \
                            box as _fbox
                        from shapely.ops import \
                            unary_union as _uu_bk
                        _bf = _lbm.bank_mask_faces(_lb_grid)
                        if _bf:
                            _excl = [r["poly"]
                                     for r in canopy_records]
                            _excl += [_p for _k, _p in areas
                                      if _k in (
                                          "forest", "veg_slow",
                                          "veg_walk", "veg_fight",
                                          "under_slow",
                                          "under_fight", "paved",
                                          "roof", "water",
                                          "garden", "pitch_grass")]
                            _excl += list(buildings)
                            _ex_u = _uu_bk(_excl) if _excl \
                                else None
                            _frame = _fbox(-half_w, -half_h,
                                            half_w, half_h)
                            _n_bf = 0
                            for _f in _bf:
                                _g = _f.intersection(_frame)
                                if _ex_u is not None:
                                    _g = _g.difference(_ex_u)
                                for _q in \
                                        _gen._polygonal_parts(_g):
                                    if _q.area >= 100.0:
                                        canopy_records.append({
                                            "kind": "veg_walk",
                                            "poly": _q,
                                            "source": "canopy",
                                            "lb_status": "ok",
                                            "evidence":
                                                "陡岸密植面（岸坡"
                                                "＋冠层掩膜生成，"
                                                "v6.52）"})
                                        _n_bf += 1
                            if _n_bf:
                                print(f"  综合：陡岸密植面生成 "
                                      f"{_n_bf} 面（岸坡掩膜补"
                                      "空白，v6.52）")
                    except Exception as _e:
                        print(f"  综合：陡岸面生成跳过（{_e}）")
                    # 崖下带面生成（2026-11-19 定案）：崖壁
                    # 下方陡破碎带仅凭地形位置判深绿，不
                    # 要求冠层证据（山顶北坡实证：植物不
                    # 高、成图整带深绿）。坡度带成面、只
                    # 补空白，落 408 记录。
                    try:
                        from shapely.geometry import \
                            box as _fbox2
                        from shapely.ops import \
                            unary_union as _uu_cf
                        _cf = _lbm.cliff_foot_faces(_lb_grid)
                        if _cf:
                            _excl2 = [r["poly"]
                                      for r in canopy_records]
                            _excl2 += [_p for _k, _p in areas
                                       if _k in (
                                           "forest", "veg_slow",
                                           "veg_walk", "veg_fight",
                                           "under_slow",
                                           "under_fight", "paved",
                                           "roof", "water",
                                           "garden",
                                           "pitch_grass")]
                            _excl2 += list(buildings)
                            _ex2_u = _uu_cf(_excl2) \
                                if _excl2 else None
                            _frame2 = _fbox2(-half_w, -half_h,
                                              half_w, half_h)
                            _n_cf = 0
                            for _f in _cf:
                                _g = _f.intersection(_frame2)
                                if _ex2_u is not None:
                                    _g = _g.difference(_ex2_u)
                                for _q in \
                                        _gen._polygonal_parts(_g):
                                    if _q.area >= 100.0:
                                        canopy_records.append({
                                            "kind": "veg_walk",
                                            "poly": _q,
                                            "source": "canopy",
                                            "lb_status": "ok",
                                            "evidence":
                                                "崖下带（地形位置"
                                                "判深绿，2026-11"
                                                "-19 定案）"})
                                        _n_cf += 1
                            if _n_cf:
                                print(f"  综合：崖下带面生成 "
                                      f"{_n_cf} 面（地形位置判"
                                      f"深绿，定案）")
                    except Exception as _e:
                        print(f"  综合：崖下带生成跳过（{_e}）")
                # 林内场重判（综合判断，2026-11-19；注
                # 释口径经审计 P-3 修正，2026-11-20）：
                # 北坡对照实测——成图画白（405）的林块，
                # 低带占用中位仅为不画白块的约 1/5。现行
                # 判据（r33/r38 定案）：唯一判据是林下低
                # 带占用场（27 m 移动窗、9 m 格）——≤0.15
                # 判 405、0.15–0.28 判 406 缘带；冠层不
                # 参与判定（成图白斑冠层 0.60–1.00，冠层
                # 条件 ≤0.55 是伪判据、已撤销，旧注释曾
                # 误留 ≤0.20＋冠层 ≤0.55 口径，特此更
                # 正）。连通簇 ≥5 格、≥50% 落在现有植被
                # 面内者成面（最终面 ≥200 m²）。公园/城
                # 市语境（郊野口径另行）。
                if not _wild and style == "sprint":
                    try:
                        from shapely.geometry import \
                            box as _wbox, Point as _wpt
                        from shapely.ops import \
                            unary_union as _uu_w
                        from shapely.strtree import \
                            STRtree as _STR
                        from scipy import ndimage as _ndi
                        _veg_src = [r["poly"]
                                    for r in canopy_records]
                        _veg_src += [_p for _k, _p in areas
                                     if _k in (
                                         "forest", "veg_slow",
                                         "veg_walk", "veg_fight",
                                         "under_slow",
                                         "under_fight")]
                        if _veg_src:
                            _veg_u = _uu_w(_veg_src)
                            _tree = _STR(_veg_src)
                            _gh = _lb_grid.g_half
                            _dh2 = _lb_grid.d_half
                            _band = _lb_grid.band_c3
                            _mh3 = _lb_grid.maxh3
                            _vx0, _vy0, _vx1, _vy1 = \
                                _veg_u.bounds
                            # 判读单位与统计窗分离（r31
                            # 诊断定案）：格 9 m 逐格判，
                            # 统计用 27 m 移动窗——块对
                            # 齐判读（r30）对相位敏感且
                            # 漏判林缘，格太小（r29，
                            # 9 m 窗）则被单个树冠格隔
                            # 断。移动窗与离线证据的测
                            # 量方式一致（窗心即判读点）。
                            _cs = 9.0
                            _nx = int((_vx1 - _vx0) / _cs) + 1
                            _ny = int((_vy1 - _vy0) / _cs) + 1
                            _lbv = np.full((_ny, _nx),
                                           np.nan)
                            _n_tested = 0
                            for _iy in range(_ny):
                                for _ix in range(_nx):
                                    _cx = _vx0 + (_ix + 0.5) \
                                        * _cs
                                    _cy = _vy0 + (_iy + 0.5) \
                                        * _cs
                                    _pt9 = _wpt(_cx, _cy)
                                    _hit = _tree.query(
                                        _pt9,
                                        predicate="intersects")
                                    if not any(
                                            _veg_src[_hi].covers(
                                                _pt9)
                                            for _hi in _hit):
                                        continue
                                    _e, _n = \
                                        _lb_grid.to_en(
                                            _cx, _cy)
                                    _cc = int(_e + _gh)
                                    _rr = int(_gh - _n)
                                    _sub = _band[
                                        max(0, _rr - 13):
                                        _rr + 14,
                                        max(0, _cc - 13):
                                        _cc + 14]
                                    if _sub.size == 0 or \
                                            np.all(np.isnan(
                                                _sub)):
                                        continue
                                    _lbm9 = float(np.nanmean(
                                        _sub))
                                    _dc = int((_e + _dh2)
                                              / 3.0)
                                    _dr = int((_dh2 - _n)
                                              / 3.0)
                                    _mh = _mh3[
                                        max(0, _dr - 4):
                                        _dr + 5,
                                        max(0, _dc - 4):
                                        _dc + 5]
                                    _ok = _mh > -900
                                    if _ok.sum() == 0:
                                        continue
                                    # 冠层占比 _canf 已删
                                    # （审计 P-3）：r33 撤
                                    # 销冠层判据时只删了使
                                    # 用、没删计算，死代码
                                    # 清除。
                                    _n_tested += 1
                                    # 判据定案（r32 后逐斑
                                    # 实测）：成图白斑冠层
                                    # 0.60–1.00——成熟林冠
                                    # 闭合而林下空，照样白。
                                    # 冠层不参与判定（它只
                                    # 分林地/空地，底层已
                                    # 定）；唯一判据是林下
                                    # 低带占用场。r38 定点
                                    # 诊断定案：西坡林地被
                                    # 林分级整片判 410，而
                                    # 成图九成白——林分粒度
                                    # 是天花板，须以场代面
                                    # 重判：405 带 ≤0.15、
                                    # 406 缘带 0.15–0.28。
                                    _lbv[_iy, _ix] = _lbm9
                            # 场数据留给终局的本体内面纠
                            # 正工序复用（原点/格距同封存）
                            _lbv_field = (_lbv, _vx0, _vy0,
                                          _cs)
                            # 闭合冠层守卫用密度场（审计
                            # M-2，2026-11-20）：与本体还
                            # 原同法——maxh ≥2 m 树冠掩膜
                            # 的 27 m 窗均值。场重判原无
                            # 此守卫：闭合冠层下低带读空
                            # 是低可信（2026-11-19 14:45
                            # 实勘定案），不得据此切 405。
                            _dens_rg = None
                            try:
                                _tf_rg = (
                                    (_lb_grid.maxh3 >= 2.0)
                                    & (_lb_grid.maxh3
                                       > -900)).astype(float)
                                _dens_rg = _ndi.uniform_filter(
                                    _tf_rg, size=9,
                                    mode="nearest")
                            except Exception:
                                _dens_rg = None
                            # 场重判成面门（T-1 分表，
                            # 2026-11-20）：白斑实务下限
                            # 森林 110 m²（Uppill M3）、
                            # 本工序原一律 200——审计
                            # M-4 实证 110–200 m² 的成
                            # 图白斑在短距离帧画不出。
                            # 按场地分：sprint 取 110
                            # （仍远高于短距离纸面换算
                            # ≈18 m²——本工序原生分辨
                            # 率是 9 m 格＋27 m 窗，再
                            # 低只有格噪声）；forest
                            # 维持 200（保守、KEW 门
                            # 看护，改值待议）。
                            _rg_min = 110.0 \
                                if style == "sprint" \
                                else 200.0
                            _blk_src = None
                            for _band_grid, _band_kind, \
                                    _band_wire in (
                                    (_lbv <= 0.15,
                                     "forest", True),
                                    ((_lbv > 0.15)
                                     & (_lbv <= 0.28),
                                     "veg_slow", False)):
                                _lab, _nlab = _ndi.label(
                                    _band_grid)
                                _comp = []
                                for _li in range(1,
                                                 _nlab + 1):
                                    _cells = np.argwhere(
                                        _lab == _li)
                                    if len(_cells) < 5:
                                        continue
                                    _sq = []
                                    for _iy, _ix in _cells:
                                        _sq.append(_wbox(
                                            _vx0 + _ix * _cs,
                                            _vy0 + _iy * _cs,
                                            _vx0 + (_ix + 1)
                                            * _cs,
                                            _vy0 + (_iy + 1)
                                            * _cs))
                                    _cu = _uu_w(_sq)
                                    if _cu.intersection(
                                            _veg_u).area \
                                            < 0.5 * _cu.area:
                                        continue
                                    _sm = _gen \
                                        ._smooth_one_poly(
                                            _cu, 0.8, 2.0)
                                    if _sm is not None and \
                                            not _sm.is_empty:
                                        _comp.append(_sm)
                                if not _comp:
                                    continue
                                _comp_u = _uu_w(_comp)
                                _blk = [LineString(_cs2)
                                        .buffer(2.5)
                                        for _h, _cs2 in roads
                                        if len(_cs2) >= 2]
                                _blk += [_p for _k, _p in areas
                                         if _k in ("water",
                                                   "paved",
                                                   "roof")]
                                _blk += list(buildings)
                                if _blk:
                                    _comp_u = _comp_u.difference(
                                        _uu_w(_blk))
                                _final = [q for q in
                                          _gen._polygonal_parts(
                                              _comp_u)
                                          if q.area >= _rg_min]
                                if _final:
                                    _fin_u = _uu_w(_final)
                                    _kept_rec = []
                                    for _r in canopy_records:
                                        _df = _r["poly"] \
                                            .difference(_fin_u)
                                        if _df.is_empty:
                                            continue
                                        for _q in \
                                                _gen \
                                                ._polygonal_parts(
                                                    _df):
                                            if _q.area >= 30.0:
                                                _nr = dict(_r)
                                                _nr["poly"] = _q
                                                _kept_rec.append(
                                                    _nr)
                                    canopy_records[:] = \
                                        _kept_rec
                                    _na = 0
                                    _new_areas = []
                                    for _k, _p in areas:
                                        if _k in (
                                                "veg_slow",
                                                "veg_walk",
                                                "veg_fight",
                                                "under_slow",
                                                "under_fight"):
                                            _df = _p.difference(
                                                _fin_u)
                                            for _q in \
                                                    _gen \
                                                    ._polygonal_parts(
                                                        _df):
                                                if _q.area >= 30.0:
                                                    _new_areas \
                                                        .append(
                                                            (_k,
                                                             _q))
                                        else:
                                            _new_areas.append(
                                                (_k, _p))
                                    areas[:] = _new_areas
                                    _n_guard = 0
                                    for _q in _final:
                                        # 只进冠层记录一处
                                        # 代表：areas 绿面已
                                        # 在上方切洞，冠层层
                                        # 画在 areas 之上，
                                        # 盖洞即成图。
                                        _q_kind = _band_kind
                                        _q_ev = ("林内场重判（低"
                                                 "带占用场代林分"
                                                 "级，综合判断）")
                                        if _band_kind == "forest" \
                                                and _dens_rg \
                                                is not None:
                                            _dm_rg = _grid_mean(
                                                _dens_rg, _q)
                                            if _dm_rg is not None \
                                                    and _dm_rg \
                                                    >= 0.75:
                                                # 闭合冠层守卫
                                                # （M-2）：低带
                                                # 读空低可信，
                                                # 伴生推定 406。
                                                _q_kind = "veg_slow"
                                                _q_ev = (
                                                    "林内场重判＋闭"
                                                    "合冠层守卫（面"
                                                    "内冠层密度 "
                                                    f"{_dm_rg:.2f}"
                                                    " ≥0.75，低带读"
                                                    "空低可信，伴生"
                                                    "推定 406，审计 "
                                                    "M-2）")
                                                _n_guard += 1
                                        canopy_records.append({
                                            "kind": _q_kind,
                                            "poly": _q,
                                            "source": "canopy",
                                            "lb_status": "ok",
                                            "evidence": _q_ev})
                                        if _band_wire and \
                                                _q_kind == "forest":
                                            _fringe405.append(
                                                _q)
                                        _na += 1
                                    if _n_guard:
                                        print(f"  综合：场重判闭"
                                              f"合冠层守卫 "
                                              f"{_n_guard} 面（低带"
                                              f"读空低可信，405→"
                                              f"406 伴生推定，M-2）")
                                    print(f"  综合：林内场重判 "
                                          f"{_na} 面（"
                                          f"{_band_kind} 带，低"
                                          f"带占用场，综合判断）")
                            print(f"  综合：林内场重判诊断——"
                                  f"测试格 {_n_tested}、405 带格 "
                                  f"{int((_lbv <= 0.15).sum())}、"
                                  f"406 带格 "
                                  f"{int(((_lbv > 0.15) & (_lbv <= 0.28)).sum())}")
                    except Exception as _e:
                        print(f"  综合：林缘补白跳过（{_e}）")
                # 林分本体还原（综合判断，2026-11-19）：
                # 绘制顺序是冠层垫底、areas 在上；低带块
                # 内多道工序（实测化写回/回切/分斑/收缩）
                # 按「冠层在上」挖除 areas 林面，被挖的
                # 林分本体既无 areas 面、又压住冠层，整
                # 片林子在图上消失露黄（西坡混淆矩阵实
                # 证：成图林地处我方约六成黄）。以块前
                # 林面并集为本体：现 areas 植被与冠层记
                # 录都未覆盖的余部 ≥200 m² 还原 405。
                try:
                    if _orig_veg_u is not None:
                        from shapely.ops import \
                            unary_union as _uu_rb
                        _cov = [_p for _k, _p in areas
                                if _k in ("forest",
                                          "veg_slow",
                                          "veg_walk",
                                          "veg_fight",
                                          "under_slow",
                                          "under_fight")]
                        _cov += [r["poly"]
                                 for r in canopy_records]
                        _cov_u = _uu_rb(_cov) if _cov \
                            else None
                        # 林分体扩展（综合判断，2026-11
                        # -19 抽样实证）：成图白色林地只
                        # 25% 在 OSM 林面内、68% 只在冠
                        # 层林分下——公园林地常无 OSM 多
                        # 边形，林分本体由树冠林分自身
                        # 界定：maxh≥2 的连片树冠（闭合
                        # ＋填洞后覆盖 ≥50%、面积 ≥2500
                        # m²）即林分体，并入本体来源。
                        _body_u = _orig_veg_u
                        try:
                            if not _wild:
                                from scipy import ndimage \
                                    as _ndi_s
                                from shapely.geometry import \
                                    box as _sbox
                                # 林分体＝冠层密度场（以
                                # 场代面，2026-11-19 定
                                # 案）：3 m 树冠掩膜的
                                # 27 m 窗均值 ≥0.55 为林
                                # 分——原始连通域在公园
                                # 里全园连成一片（实测巨
                                # 型连通域 10 万格），组
                                # 件法不成立；密度场才分
                                # 得开闭合林分与散冠草地
                                # （林内实测场值 0.86–
                                # 1.00、开阔地约 0.14）。
                                _mh = _lb_grid.maxh3
                                _treef = ((_mh >= 2.0)
                                          & (_mh > -900)) \
                                    .astype(float)
                                _dens = _ndi_s \
                                    .uniform_filter(
                                        _treef, size=9,
                                        mode="nearest")
                                # 专名保存：后段平面块把
                                # _dens 复用为浮点，后段的
                                # 升面/垫底只认 _dens_veg。
                                _dens_veg = _dens
                                _bm = _dens >= 0.55
                                _bl, _bn = _ndi_s.label(_bm)
                                _stands = []
                                for _si in range(1, _bn + 1):
                                    _cm = _bl == _si
                                    if int(_cm.sum()) < 280:
                                        continue
                                    _holes = _ndi_s \
                                        .binary_fill_holes(
                                            _cm) & ~_cm
                                    _hl, _hn = _ndi_s.label(
                                        _holes)
                                    _small = np.isin(
                                        _hl, [h for h in
                                              range(1, _hn + 1)
                                              if int((_hl == h)
                                                     .sum())
                                              <= 25])
                                    _filled = _cm | _small
                                    # 9 m 降采样多边形化
                                    _fh, _fw = _filled.shape
                                    _pad = np.zeros(
                                        (432, 432), dtype=bool)
                                    _pad[:_fh, :_fw] = _filled
                                    _ds = _pad.reshape(
                                        144, 3, 144, 3).any(
                                            axis=(1, 3))
                                    _cells = []
                                    _jj, _ii = np.nonzero(
                                        _ds)
                                    for _j2, _i2 in zip(
                                            _jj, _ii):
                                        _c9 = 3.0 * \
                                            _lb_grid.d_step
                                        _e0 = -_lb_grid.d_half \
                                            + _i2 * _c9
                                        _n0 = _lb_grid.d_half \
                                            - _j2 * _c9
                                        _xa, _ya = \
                                            _lb_grid.to_xy(
                                                _e0,
                                                _n0 - _c9)
                                        _xb, _yb = \
                                            _lb_grid.to_xy(
                                                _e0 + _c9, _n0)
                                        _cells.append(_sbox(
                                            min(_xa, _xb),
                                            min(_ya, _yb),
                                            max(_xa, _xb),
                                            max(_ya, _yb)))
                                    if _cells:
                                        _stands.append(
                                            _uu_rb(_cells))
                                if _stands:
                                    _body_u = _uu_rb(
                                        [_body_u] + _stands)
                                    print(f"  综合：林分体"
                                          f"扩展 "
                                          f"{len(_stands)} 片"
                                          f"（冠层密度场界定"
                                          f"本体，综合判断）")
                        except Exception as _se:
                            print(f"  综合：林分体扩展跳过"
                                  f"（{_se}）")
                        # 本体草坪剔除（树/草地面则，
                        # 2026-11-19 晚）：密度场圈出的
                        # 「林分」若不锚在 OSM 林面上、
                        # 地面灌木占比 ≤0.08 且冠层未密
                        # 封（密度 <0.92），实为草坪上
                        # 种的树——本体退让，还原/垫
                        # 底/地板都不许把它涂成林地
                        # （北侧沿路草坪带实证：成图
                        # 黄＋树点，我们涂成白绿镶嵌）。
                        # 同时在此首建浓点占比场 _share_sv，
                        # 供后段纠正/垫底复用。
                        try:
                            if "_lbv_field" in dir() \
                                    and _lb_grid is not None:
                                from scipy import \
                                    ndimage as _ndi_x
                                _sh1 = _ndi_x \
                                    .uniform_filter(
                                        (_lb_grid.band_c3
                                         > 0.28).astype(
                                             float),
                                        size=27,
                                        mode="nearest")
                                _fvx, _fx0x, _fy0x, \
                                    _fcsx = _lbv_field
                                _share_sv = np.full(
                                    _fvx.shape, np.nan)
                                # 连片支撑：81 m 窗内高密
                                # 度格占比——真林分内部
                                # ≈1.0，草坪上的树排/树丛
                                # <0.6。剔除须支撑不足，
                                # 防把林内空地（西坡实
                                # 证）误剔出本体（r58 教
                                # 训：无支撑门剔了 13.3
                                # 万 m²、西坡泛黄）。
                                _sup = _ndi_x \
                                    .uniform_filter(
                                        (_dens_veg >= 0.55)
                                        .astype(float),
                                        size=27,
                                        mode="nearest")
                                _excl = []
                                for _iy in range(
                                        _fvx.shape[0]):
                                    for _ix in range(
                                            _fvx.shape[1]):
                                        _cx = _fx0x + (
                                            _ix + 0.5) \
                                            * _fcsx
                                        _cy = _fy0x + (
                                            _iy + 0.5) \
                                            * _fcsx
                                        _e, _n = \
                                            _lb_grid.to_en(
                                                _cx, _cy)
                                        _gi = int(
                                            _e + _lb_grid
                                            .g_half)
                                        _gj = int(
                                            _lb_grid.g_half
                                            - _n)
                                        if not (0 <= _gj
                                                < _sh1
                                                .shape[0]
                                                and 0 <= _gi
                                                < _sh1
                                                .shape[1]):
                                            continue
                                        _shv = float(
                                            _sh1[_gj,
                                                 _gi])
                                        _share_sv[_iy, _ix] = \
                                            _shv
                                        if _shv > 0.08:
                                            continue
                                        _ix_d = _d_idx(
                                            _e, _n, _dens_veg)
                                        if _ix_d is None:
                                            continue
                                        _dj, _di = _ix_d
                                        if float(
                                                _dens_veg[
                                                    _dj,
                                                    _di]) \
                                                >= 0.92:
                                            continue
                                        if float(
                                                _sup[_dj,
                                                     _di]) \
                                                >= 0.60:
                                            continue
                                        _cb = _sbox(
                                            _fx0x + _ix
                                            * _fcsx,
                                            _fy0x + _iy
                                            * _fcsx,
                                            _fx0x + (
                                                _ix + 1)
                                            * _fcsx,
                                            _fy0x + (
                                                _iy + 1)
                                            * _fcsx)
                                        if _orig_veg_u \
                                                is not None \
                                                and _cb \
                                                .intersection(
                                                    _orig_veg_u) \
                                                .area \
                                                >= 40.0:
                                            continue
                                        _excl.append(_cb)
                                if _excl:
                                    _ex_u = _uu_rb(
                                        _excl)
                                    _before = \
                                        _body_u.area
                                    _body_u = \
                                        _body_u.difference(
                                            _ex_u)
                                    print(
                                        f"  综合：本体草坪"
                                        f"剔除 "
                                        f"{_before - _body_u.area:.0f}"
                                        f" m²（草坪种树不"
                                        f"入林分本体）")
                        except Exception as _xe:
                            print(f"  综合：本体草坪剔除"
                                  f"跳过（{_xe}）")
                        _rem = _body_u if _cov_u is None \
                            else _body_u.difference(_cov_u)
                        # 降格避让：地面层已判为草坪的面
                        # （信号覆盖 <35%）不许被还原复
                        # 活（r45 东坡教训：密冠草皮坡被
                        # 密度场圈回、误白 41% vs 成图
                        # 16%）——判过的结论优先于本体
                        # 还原。
                        if _demoted_u is not None:
                            _rem = _rem.difference(
                                _demoted_u)
                        _blk3 = [_p for _k, _p in areas
                                 if _k in ("water", "paved",
                                           "roof", "garden",
                                           "flowerbed")]
                        _blk3 += list(buildings)
                        if _blk3:
                            _rem = _rem.difference(
                                _uu_rb(_blk3))
                        # 场门（综合判断）：低带占用场
                        # >0.28 的地面是绿级灌木层——
                        # 还原不得把它洗白（r43 首版
                        # 成图绿地被白过半）；该处留给
                        # 绿级工序，无绿面覆盖时露底待
                        # 判，不冒进涂白。
                        try:
                            if "_lbv" in dir() \
                                    and _lbv is not None:
                                from shapely.geometry import \
                                    box as _dbox
                                _dcells = []
                                _dys, _dxs = np.nonzero(
                                    _lbv > 0.28)
                                for _iy2, _ix2 in zip(
                                        _dys, _dxs):
                                    _ex = -_lb_grid.g_half \
                                        + _ix2 * 9.0
                                    _ny = _lb_grid.g_half \
                                        - _iy2 * 9.0
                                    _xa, _ya = \
                                        _lb_grid.to_xy(
                                            _ex, _ny - 9.0)
                                    _xb, _yb = \
                                        _lb_grid.to_xy(
                                            _ex + 9.0, _ny)
                                    _dcells.append(_dbox(
                                        min(_xa, _xb),
                                        min(_ya, _yb),
                                        max(_xa, _xb),
                                        max(_ya, _yb)))
                                if _dcells:
                                    _rem = _rem.difference(
                                        _uu_rb(_dcells))
                        except Exception:
                            pass
                        _n_rb = 0
                        _n_rb6 = 0
                        for _q in _gen._polygonal_parts(_rem):
                            if _q.area >= 200.0:
                                # 闭合冠层分流（2026-11
                                # -19 实勘定案）：冠层密
                                # 度 ≥0.75 处激光看不见
                                # 林床，低带「空」低可信
                                # ——西坡红圈林分冠下实
                                # 有伴生林（黑莓毯＋幼树
                                # 灌丛，实勘 q6 应为
                                # 410），还原默认 406 伴
                                # 生推定，不判 405；开敞
                                # 处照旧 405。
                                _kind_rb = "forest"
                                try:
                                    if "_dens" in dir() \
                                            and _dens is not None:
                                        # 守卫按面内密度均
                                        # 值（审计 M-2 改
                                        # 进：原质心一格采
                                        # 样整面一票定级，
                                        # 边缘格噪声大）。
                                        _dm_rb = _grid_mean(
                                            _dens, _q)
                                        if _dm_rb is not None \
                                                and _dm_rb \
                                                >= 0.75:
                                            _kind_rb = "veg_slow"
                                except Exception:
                                    pass
                                areas.append((_kind_rb, _q))
                                org_meta["area_meta"].append({
                                    "evidence": "林分本体还原"
                                        "（低带块挖除余部，"
                                        "综合判断）"
                                        if _kind_rb == "forest"
                                        else "林分本体还原"
                                        "（闭合冠层伴生推定"
                                        " 406，实勘定案）",
                                    "confidence": "medium",
                                    "key": "stand_body_405"})
                                _n_rb += 1
                                if _kind_rb == "veg_slow":
                                    _n_rb6 += 1
                        if _n_rb:
                            print(f"  综合：林分本体还原 "
                                  f"{_n_rb} 面（405，综合判断；"
                                  f"其中闭合冠层伴生推定 406 "
                                  f"{_n_rb6} 面）")
                except Exception as _e:
                    print(f"  综合：林分本体还原跳过（{_e}）")
                _r112_watch(areas, "还原后")
                # 崖下带下限·还原后复核（r102）：场重判与
                # 本体还原新生的 405 面在前一时点（陡岸通
                # 则后）尚不存在——南带西段白面即还原面，
                # 故在此对全记录复跑下限通道（已 ≥408 者
                # 自动跳过，幂等）。
                try:
                    from shapely.geometry import \
                        Point as _Pt_cf2
                    _cf_prot2 = [
                        _Pt_cf2(-99.0, 24.0).buffer(20.0),
                        _Pt_cf2(-258.0, -65.0).buffer(18.0)]
                    _cf_prot2 += [
                        _Pt_cf2(_qx, _qy).buffer(15.0)
                        for _qx, _qy in (
                            (-73.0, 48.0), (-246.0, 46.0),
                            (-263.0, -85.0),
                            (-149.0, -145.0),
                            (-58.0, -201.0))]
                    areas, _ff2_st = \
                        _lbm.apply_cliff_foot_floor_all(
                            canopy_records, areas, org_meta,
                            _lb_grid, _cf_prot2)
                    _ff2_n = (_ff2_st["converted"]
                              + _ff2_st["split"])
                    if _ff2_n:
                        print(f"  综合：崖下带下限·还原后复"
                              f"核 命中 {_ff2_n} 面、下限面"
                              f"积 {_ff2_st['area']:.0f} m²"
                              " → ≥408（r102）")
                        for _hx, _hy, _hk, _ha, _hfa in \
                                _ff2_st["hits"]:
                            print(f"    [clifffloor2] "
                                  f"({_hx:+.0f},{_hy:+.0f}) "
                                  f"{_hk}→408 面 {_ha:.0f} "
                                  f"m²、下限 {_hfa:.0f} m²")
                except Exception as _e:
                    print(f"  综合：崖下带下限复核跳过"
                          f"（{_e}）")
                # 冠层记录升面（综合判断，2026-11-19）：
                # 绘制顺序冠层垫底、areas 在上——只有冠
                # 层记录、地面被公园底面（park/open）整
                # 张盖住的林地，记录判级再对也不出图
                # （山顶北缘带实证：成图深绿、我方读出
                # 61% 黄）。把仅被底面覆盖、且处在闭合
                # 冠层林分内（密度场 ≥0.60，防散冠草坪
                # 误升）的记录部分升为 areas 面（≥200
                # m²），判级以记录为准。
                try:
                    if not _wild and "_dens" in dir() \
                            and _dens is not None:
                        from shapely.ops import \
                            unary_union as _uu_pr
                        _base = [_p for _k, _p in areas
                                 if _k in ("park", "open")]
                        _veg_a = [_p for _k, _p in areas
                                  if _k in ("forest",
                                            "veg_slow",
                                            "veg_walk",
                                            "veg_fight",
                                            "under_slow",
                                            "under_fight")]
                        _blk_a = [_p for _k, _p in areas
                                  if _k in ("water", "paved",
                                            "roof", "garden",
                                            "flowerbed")]
                        _blk_a += list(buildings)
                        if _base:
                            _base_u2 = _uu_pr(_base)
                            _cov_a = _uu_pr(
                                _veg_a + _blk_a) \
                                if (_veg_a or _blk_a) \
                                else None
                            _n_pr = 0
                            for _r in canopy_records:
                                _g = _r["poly"].intersection(
                                    _base_u2)
                                if _cov_a is not None:
                                    _g = _g.difference(_cov_a)
                                # 降格裁决优先（r52 修复）：
                                # 已判草皮的地面不许被记录
                                # 升面翻绿——r51 东坡树林
                                # （cov 0.187 已降格）被自家
                                # 记录整片翻绿，窗口绿占比
                                # 51% vs 成图 9%。
                                if "_demoted_u" in dir() \
                                        and _demoted_u \
                                        is not None:
                                    _g = _g.difference(
                                        _demoted_u)
                                for _q in \
                                        _gen._polygonal_parts(_g):
                                    if _q.area < 120.0:
                                        continue
                                    _ce = _q.centroid
                                    _ee, _nn = \
                                        _lb_grid.to_en(
                                            _ce.x, _ce.y)
                                    _ix_d = _d_idx(
                                        _ee, _nn, _dens)
                                    if _ix_d is None:
                                        continue
                                    _dj, _di = _ix_d
                                    if float(_dens[_dj, _di]) \
                                            < 0.60:
                                        continue
                                    # 地面证据门（r66）：升
                                    # 面须有低带地面信号
                                    # （cov ≥0.20）——只有
                                    # 冠层密度、地面是草坪
                                    # 的（沿路植树带：北带
                                    # 4,274 m² 席 cov 实测
                                    # 0.12–0.18、浓点占比
                                    # 0.01–0.07）不升，留
                                    # 草坪＋树点（成图口
                                    # 径）。
                                    _cov_pr = _lbm \
                                        .signal_coverage(
                                            _lb_grid, _q,
                                            _lbm.LADDER_406)
                                    if _cov_pr is not None \
                                            and _cov_pr < 0.20:
                                        continue
                                    areas.append(
                                        (_r["kind"], _q))
                                    org_meta["area_meta"] \
                                        .append({
                                            "evidence":
                                                "冠层记录升面"
                                                "（公园底面覆盖"
                                                "区，综合判断）",
                                            "confidence":
                                                "medium",
                                            "key":
                                                "canopy_promote"})
                                    _n_pr += 1
                            if _n_pr:
                                print(f"  综合：冠层记录升面 "
                                      f"{_n_pr} 面（公园底面"
                                      f"覆盖区，判级以记录"
                                      f"为准）")
                except Exception as _pe:
                    print(f"  综合：冠层记录升面跳过（{_pe}）")
                canopy_draw = [(r["kind"], r["poly"])
                               for r in canopy_records]
                print(f"  综合：点云低带裁决 {_lb_stats['covered']}"
                      f"/{_lb_stats['stands']} 面有覆盖"
                      f"（{_lb_grid.source_note}，"
                      f"{_lb_stats['caliber']} 口径）——默认级落档 "
                      f"{_lb_stats['ladder_set']}、倾斜 "
                      f"{_lb_stats['tilted']}、未定对 "
                      f"{_lb_stats['boundary_pairs']}、地面门未知 "
                      f"{_lb_stats['gate_unknown']}、先验冲突 "
                      f"{_lb_stats['conflicts']}、410 候选 "
                      f"{_lb_stats['candidates']} 片（高置信 "
                      f"{_lb_stats['cand_high']}）、分布定级 "
                      f"{_lb_stats.get('dist_graded', 0)}、林分细分 "
                      f"{_lb_stats.get('segmented', 0)}")
            else:
                print(f"  综合：点云低带层未启用（{_lb_err}），"
                      "植被按冠层结构＋知识库口径")
        except Exception as _e:
            print(f"  综合：点云低带裁决跳过（{_e}）")
    # 电力线走廊（v6.40，Camosun 复拆 §5 修正）：OSM 只有
    # power=line 线要素、无任何走廊/清理带面——成图的亮绿
    # 清理带是实勘知识，属数据上限：不凭线宽臆造带面（本
    # 轮初版的固定 20 m 切面已撤），改在核勘清单立「走廊
    # 清理带待核」疑问项（见核勘接线处），实勘确认宽度/
    # 等级后由编辑器补绘。
    # 近建筑判定用的全量建筑并集须在林地建成区抑制之前留存
    # （抑制后 buildings 只剩大地物，近建筑先验会漏判——
    # McCartney 首测 77 段只标出 7 段的教训）
    _bld_all_u = None
    try:
        if buildings:
            _bld_all_u = unary_union(buildings)
    except Exception:
        _bld_all_u = None
    derived_builtup = []
    if style == "forest":
        (areas, org_meta["area_meta"], buildings, feature_pts,
         derived_builtup, _drawn_in) = _gen.forest_builtup(
            areas, org_meta["area_meta"], buildings, feature_pts)
        # 治理 G1：forest 口径下 area_meta 只覆盖 organise
        # 源面前缀（其后派生面无 meta）——按前缀契约校验
        # （错位照样定位报错），新对象补标。回放模式下低带
        # 挖除块保持旧口径（meta 漂移由下游几何重配守卫
        # 兜底，与 v6.55 一致），校验放行并公告。
        if os.environ.get("ORIMAP_GOV_META_SYNC", "1") != "0":
            _gov.validate_prefix(areas, org_meta["area_meta"],
                                 "forest_builtup 返回")
        else:
            print("  治理：⚠ 回放模式 META_SYNC=0——forest "
                  "前缀校验放行（旧口径 meta 漂移已知）")
        _gov.stamp_pairs(areas, org_meta["area_meta"],
                         prefix="rs")
        if _drawn_in:
            print(f"  综合：林地建成区内建筑 {_drawn_in} 栋逐栋"
                  "绘制（Lijian 2026-11-16 定：林地框住宅逐栋画）")
        if derived_builtup:
            print(f"  综合：建筑密度推定建成区 "
                  f"{len(derived_builtup)} 片（OSM 无 landuse 处）")

    # 近建筑语境标记（v6.36 追补，Lijian 17:58）：距建筑面
    # ≤15 m 的小径段基本都是标准人行道——定级前给 road_meta
    # 打 near_building 标记（定级规则 7 的语境先验；无反证
    # 时保 ③ 实线、且不进⑥疑似/核勘）。
    # 综合版（Lijian 2026-11-16 20:30 定）：语境压过距离——
    # 林地语境（落在林地面内或距林缘 ≤15 m）的段不吃近建筑
    # 先验：林中道路不是标准步道，保留核查项＋六字段预判。
    try:
        _wood_parts = [p for k, p in areas if k == "forest"]
        _wood_buf = None
        if _wood_parts:
            _wood_u = unary_union(_wood_parts)
            _wood_buf = _wood_u.buffer(15.0)
        # 建成/开敞语境（校园先验综合版，Lijian 2026-11-16
        # 20:13「一般在 UBC 都是标准步道，尤其是环绕建筑物
        # 周边的」）：校园/铺装/公园/开敞面 ∪ 建筑 30 m 缓
        # 冲——落在此语境且不在林地语境的小径段按标准步道
        # 先验定案（无反证时）。林地语境压过本语境。
        _open_parts = [p for k, p in areas
                       if k in ("campus", "paved", "park", "open")]
        _open_u = None
        if _open_parts:
            _open_u = unary_union(_open_parts)
        _n_wc = 0
        _n_cc = 0
        if _bld_all_u is not None:
            _bld_buf = _bld_all_u.buffer(15.0)
            _bld_buf30 = _bld_all_u.buffer(30.0)
            _n_nb = 0
            for _m, (_h, _cs) in zip(org_meta["road_meta"], roads):
                if _h in PATH_CLASSES and len(_cs) >= 2:
                    _seg = LineString(_cs)
                    if _wood_buf is not None \
                            and _wood_buf.intersects(_seg):
                        _m["woodland_ctx"] = True
                        _n_wc += 1
                    if _bld_buf.intersects(_seg):
                        _m["near_building"] = True
                        _n_nb += 1
                    if not _m.get("woodland_ctx") and (
                            (_open_u is not None
                             and _open_u.intersects(_seg))
                            or _bld_buf30.intersects(_seg)):
                        _m["campus_ctx"] = True
                        _n_cc += 1
            if _n_nb:
                print(f"  综合：近建筑小径段 {_n_nb} 段"
                      f"（≤15 m，标准步道先验）")
            if _n_cc:
                print(f"  综合：建成/开敞语境小径段 {_n_cc} 段"
                      "（校园标准步道先验，林地语境除外）")
            if _n_wc:
                print(f"  综合：林地语境小径段 {_n_wc} 段"
                      "（语境压过近建筑先验，保留核查）")
    except Exception as _e:
        print(f"  综合：近建筑标记跳过（{_e}）")

    # 公园陆域旗标（r108 追加 B）：主路升级带的语境判
    # 据——陆域＝park/forest/open/campus/garden/paved
    # 面并集（公园地本身，住宅地面不在内）外扩 8 m，
    # 段长与域内长度占比记入 road_meta，供定级判「公
    # 园主路」（generalisation._classify_one_road）。
    try:
        _park_parts = [p for k, p in areas
                       if k == "park" and p is not None
                       and not p.is_empty]
        if _park_parts:
            # 主体公园核：park 面并集（3 m 缓冲重连被路
            # 网切开的碎片）中含帧心的连通分量；陆域＝
            # 核 ∪ 与核 15 m 内相接的 forest/open/
            # garden/campus/paved 面（公园的林/坪/铺装
            # 都贴核，郊区同类面隔着住宅地块贴不上）。
            # 两版实证：全帧陆域并集、并集连通分量都
            # 被缓冲织成全市开敞地网，郊区人行道漏升。
            from shapely.geometry import Point as _PtB
            _pu = unary_union(_park_parts).buffer(3.0)
            if _pu.geom_type == "MultiPolygon":
                _lparts = list(_pu.geoms)
            elif _pu.geom_type == "Polygon":
                _lparts = [_pu]
            else:
                _lparts = [g for g in getattr(
                    _pu, "geoms", [])
                    if g.geom_type == "Polygon"]
            _hit = [p for p in _lparts
                    if p.contains(_PtB(0.0, 0.0))]
            _core = _hit[0] if _hit else max(
                _lparts, key=lambda p: p.area)
            _core_b = _core.buffer(15.0)
            _land_sel = [_core] + [
                p for k, p in areas
                if k in ("forest", "open", "garden",
                         "campus", "paved")
                and p is not None and not p.is_empty
                and p.intersects(_core_b)]
            _land_u = unary_union(_land_sel).buffer(8.0)
            _n_pl = 0
            for _m, (_h, _cs) in zip(org_meta["road_meta"],
                                     roads):
                if len(_cs) < 2:
                    continue
                _seg = LineString(_cs)
                _m["seg_len_m"] = float(_seg.length)
                try:
                    _in = _seg.intersection(_land_u)
                    _frac = (_in.length / _seg.length
                             if _seg.length > 0 else 0.0)
                except Exception:
                    _frac = 0.0
                if _frac >= 0.6:
                    _m["park_land"] = True
                    _n_pl += 1
            if _n_pl:
                print(f"  综合：公园陆域段 {_n_pl} 段"
                      f"（主路升级带语境旗标，r108 B）")
    except Exception as _e:
        print(f"  综合：公园陆域标记跳过（{_e}）")

    # 台面候选 + 陡径判台阶（v6.47，QE 复刻对照——平面与
    # 台阶专项）：HRDEM 细网格（≤2 m）上提取贴坎台面（只
    # 立项不落图，v6.39 同进同出口径）；footway/path 沿线
    # 坡度 ≥30% 持续 ≥5 m 且攀坎（4 m 内有 ≥40% 坡度格）
    # 的陡段，过门者在此切出改记 steps 落图（须在
    # prepare_roads 之前，成段合并与定级按真台阶走），
    # 未过门者只立项。非 HRDEM 区整体跳过。
    bench_cands = []
    _bench_all = []
    _demoted_planes = []  # 影像第二证人否决的平面（转实勘项）
    _ortho_islands = []   # 影像提取的平面内岛（v6.54，转实勘项）
    _ortho_patches = []   # 影像提取的铺装斑块（修复批，转实勘项）
    _aprons = []          # 路网交汇口合成面（调整轮，转实勘项）
    _ortho = None
    platform_edges = []
    _bench_bank_lines = []   # 台面 Δh>1 m 唇段（104 土坎，T-3 回指）
    _short_lips = []         # <2.4 m 唇段（证据不足，转实勘，P-2）
    _bench_edge_lines = []   # 台面 Δh 0.5–1 m 唇段（105.2 边线）
    _step_drawn, _step_weak = [], []
    if elev_source == "hrdem":
        try:
            _fine2 = _sample_fine_dtm(proj, half_w, half_h,
                                       step=2.0)
            if _fine2 is not None:
                bench_cands = _gen.extract_bench_candidates(
                    *_fine2)
                _bench_all = list(bench_cands)
                # 台面立项收紧（v6.48 合并批次）：与铺装面/
                # 道路（3 m 缓冲）重叠 ≥50% 的台面多为路肩/
                # 铺装边缘，不是待勘台地——剔除（QE 首版
                # 132 处含大量此类）。
                try:
                    from shapely.ops import unary_union as _uu2
                    _hard = [p for k, p in areas
                             if k == "paved"]
                    _hard += [LineString(cs).buffer(3.0)
                              for _h, cs in roads if len(cs) >= 2]
                    if _hard:
                        _hu = _uu2(_hard)
                        _kept = []
                        for _bc in bench_cands:
                            _ov = _bc["poly"].intersection(
                                _hu).area / _bc["area"] \
                                if _bc["area"] else 0.0
                            if _ov < 0.5:
                                _kept.append(_bc)
                        if len(_kept) != len(bench_cands):
                            print(f"  综合：台面立项收紧 "
                                  f"{len(bench_cands)}→"
                                  f"{len(_kept)} 处（剔路肩/"
                                  f"铺装边缘）")
                        bench_cands = _kept
                except Exception:
                    pass
                _runs, _weak = _gen.infer_step_runs(
                    roads, *_fine2)
                if _runs:
                    roads, org_meta["road_meta"] = \
                        _gen.apply_step_runs(
                            roads, _runs,
                            org_meta["road_meta"])
                    _step_drawn = _runs
                _step_weak = _weak
                print(f"  综合：台面候选 {len(bench_cands)} 处"
                      f"（只立项）；陡径判台阶落图 "
                      f"{len(_step_drawn)} 段、仅立项 "
                      f"{len(_step_weak)} 段")
                # 影像双源核证（v6.51，实验裁决接入）：台面
                # 候选打影像铺装度置信标记（只进实勘包证据
                # 链，不作落图门——影像边缘信号无效、内部
                # 铺装度可分，见 ortho 实验报告）；平面验收
                # 的第二证人在下方平面块内执行。
                _ortho = None
                try:
                    from ortho_imagery import OrthoImagery
                    _ortho = OrthoImagery(proj, half_w, half_h)
                    if _ortho is not None and _ortho.ok:
                        _tagged = 0
                        for _bc in bench_cands:
                            _pf = _ortho.paved_fraction(
                                _bc["poly"])
                            if _pf is not None:
                                _bc["evidence"] += (
                                    f"；影像核证：铺装度 "
                                    f"{_pf:.2f}（Esri 正射影像，"
                                    f"高=偏人工铺装台面、低=偏"
                                    f"自然缓坡，仅置信参考）")
                                _tagged += 1
                        print(f"  影像：台面候选置信标记 "
                              f"{_tagged}/{len(bench_cands)} 处")
                except Exception as _oe:
                    print(f"  影像：接入跳过（{_oe}）")
                    _ortho = None
                # 台面落图（2026-11-19，Lijian 裁定改，取代
                # 「台面先不落图」：参照制图标准与测图经
                # 验——DTM/影像判读出的特征先生成、再由他
                # 实勘核实，不是不生成等他核实后补绘）：
                # 收紧后的台面候选逐个落图——影像铺装度
                # ≥0.5 者按铺装台面落面＋边线，其余以平
                # 台边线落图（地形台面）；与既有铺装面重
                # 叠 ≥80% 者跳过（平面内台面由平面块的边
                # 线通道处理）。核勘项保留，语义已在
                # build_survey_items 改为「已落图、请核实」。
                try:
                    _paved_pre = _uu2(
                        [p for k, p in areas if k == "paved"]) \
                        if any(k == "paved" for k, p in areas) \
                        else None
                    # 取舍（规则集 G2 奔跑视角/10 m 检验）：
                    # 边线只落「建成系统内的台面」——贴平面/
                    # 道路/花园/建筑 12 m 内者；开阔草地上的
                    # 孤立平坦斑在奔跑中不是可辨特征（成图
                    # 亦不画），只留核实项、不落边线。
                    _built_ctx = _uu2(
                        [p for k, p in areas
                         if k in ("paved", "garden", "roof")]
                        + [LineString(_cs).buffer(3.0)
                           for _h, _cs in roads if len(_cs) >= 2]
                        + list(buildings)) \
                        if areas else None
                    # T 口径升级（经验第二轮台地专节
                    # T-1/T-3/T-8/T-9，2026-11-19）：平台本
                    # 体无符号，只画坎唇段——逐段量细 DTM
                    # 内外高差，|Δh|<0.5 m 的平唇段不画
                    # （旧版整圈边线在缓坡上画出波浪碎圈，
                    # 即此病）；连续唇段 ≥5.6 m 才落线；
                    # 台面最大 Δh 0.5–1.0 m 走 105.2 细线
                    # （platform_edges 通道）、>1.0 m 升
                    # 104 土坎（banks 通道，齿向按坎口径
                    # 定向：行进右侧=下坡侧）；影像铺装
                    # ≥0.5 者维持铺装面＋整圈 501.1 边线。
                    _fxs, _fys, _fgrid = _fine2
                    _fdx = float(_fxs[1] - _fxs[0])
                    _fdy = float(_fys[1] - _fys[0])

                    def _z_at(_x, _y):
                        _fi = (_x - _fxs[0]) / _fdx
                        _fj = (_y - _fys[0]) / _fdy
                        _i0 = int(np.floor(_fi))
                        _j0 = int(np.floor(_fj))
                        if _i0 < 0 or _j0 < 0 or \
                                _i0 + 1 >= len(_fxs) or \
                                _j0 + 1 >= len(_fys):
                            return None
                        _tx, _ty = _fi - _i0, _fj - _j0
                        _z00 = _fgrid[_j0, _i0]
                        _z10 = _fgrid[_j0, _i0 + 1]
                        _z01 = _fgrid[_j0 + 1, _i0]
                        _z11 = _fgrid[_j0 + 1, _i0 + 1]
                        if not np.all(np.isfinite(
                                [_z00, _z10, _z01, _z11])):
                            return None
                        return float(
                            (_z00 * (1 - _tx) + _z10 * _tx)
                            * (1 - _ty)
                            + (_z01 * (1 - _tx) + _z11 * _tx)
                            * _ty)

                    _bt_face = _bt_edge = _bt_bank = 0
                    _bt_short = 0
                    for _bc in bench_cands:
                        _bp = _bc["poly"]
                        if _paved_pre is not None and \
                                _bp.intersection(
                                    _paved_pre).area \
                                >= 0.8 * _bc["area"]:
                            continue
                        if _built_ctx is not None and \
                                _bp.distance(_built_ctx) > 12.0:
                            continue
                        _pf2 = None
                        if _ortho is not None and _ortho.ok:
                            _pf2 = _ortho.paved_fraction(_bp)
                        _sm = _gen._smooth_one_poly(
                            _bp, 1.0, 2.0)
                        if _sm is None or _sm.is_empty:
                            continue
                        for _q in _gen._polygonal_parts(_sm):
                            if _pf2 is not None and _pf2 >= 0.5:
                                platform_edges.append(
                                    list(_q.exterior.coords))
                                _bt_edge += 1
                                _bc["drawn"] = True
                                areas.append(("paved", _q))
                                org_meta["area_meta"].append({
                                    "evidence": "台面落图（DTM"
                                        " 台面＋影像铺装核证 "
                                        f"{_pf2:.2f}，待实勘"
                                        "核实）",
                                    "confidence": "medium",
                                    "key": "bench_terrace_paved"})
                                _bt_face += 1
                                continue
                            _ring = list(_q.exterior.coords)
                            _cen = _q.representative_point()
                            _kept = []
                            _dh_max = 0.0
                            for _k in range(len(_ring) - 1):
                                _ax, _ay = _ring[_k]
                                _bx2, _by2 = _ring[_k + 1]
                                _mx = (_ax + _bx2) / 2.0
                                _my = (_ay + _by2) / 2.0
                                _nx = _mx - _cen.x
                                _ny = _my - _cen.y
                                _nl = float(np.hypot(_nx, _ny))
                                if _nl < 1e-6:
                                    _kept.append(None)
                                    continue
                                _nx, _ny = _nx / _nl, _ny / _nl
                                _zin = _z_at(_mx - 2.5 * _nx,
                                             _my - 2.5 * _ny)
                                _zout = _z_at(_mx + 2.5 * _nx,
                                              _my + 2.5 * _ny)
                                _zin5 = _z_at(_mx - 5.0 * _nx,
                                              _my - 5.0 * _ny)
                                _zout5 = _z_at(_mx + 5.0 * _nx,
                                               _my + 5.0 * _ny)
                                if _zin is None or \
                                        _zout is None or \
                                        _zin5 is None or \
                                        _zout5 is None:
                                    _kept.append(None)
                                    continue
                                _drop = _zin - _zout
                                _drop5 = _zin5 - _zout5
                                # 净突变判据（综合判断，
                                # 2026-11-19）：真台阶的落差
                                # 集中在唇口——±2.5 m 窗落差
                                # 应占 ±5 m 窗落差的大半；均
                                # 匀坡面两窗落差按比例（≈
                                # 0.5），那不是坎、地形已由
                                # 等高线表达，再画坎线即缺
                                # 陷。集中度 <0.62 者判为坡
                                # 面唇、不作坎段。
                                _conc = abs(_drop) / abs(_drop5) \
                                    if abs(_drop5) > 1e-6 \
                                    else 1.0
                                if abs(_drop) >= 0.5 and \
                                        _conc >= 0.62:
                                    _kept.append(_drop)
                                    _dh_max = max(
                                        _dh_max, abs(_drop))
                                else:
                                    _kept.append(None)
                            _runs = []
                            _cur = []
                            for _k, _dr in enumerate(_kept):
                                if _dr is not None:
                                    _cur.append(_k)
                                elif _cur:
                                    _runs.append(_cur)
                                    _cur = []
                            if _cur:
                                _runs.append(_cur)
                            if len(_runs) >= 2 and \
                                    _kept[0] is not None and \
                                    _kept[-1] is not None:
                                _runs = [_runs[-1]
                                         + _runs[0]] \
                                    + _runs[1:-1]
                            for _run in _runs:
                                _pts = [_ring[_run[0]]] + [
                                    _ring[_k + 1]
                                    for _k in _run]
                                _len = LineString(
                                    _pts).length
                                if _len < 2.4:
                                    # <2.4 m（0.6 mm 线符号
                                    # 下限，经验册 9.2）仅
                                    # 1–2 个 DTM 采样、证据
                                    # 不足——不静默删除（审
                                    # 计 P-2 修正）：计数并
                                    # 转实勘项，实地有坎则
                                    # 补画、无坎则销项。
                                    _bt_short += 1
                                    _cx = sum(
                                        _p[0] for _p in _pts
                                    ) / len(_pts)
                                    _cy = sum(
                                        _p[1] for _p in _pts
                                    ) / len(_pts)
                                    _short_lips.append(
                                        (_cx, _cy, _len))
                                    continue
                                if _len < 5.6:
                                    # 人工地貌不按尺寸忽略
                                    # （2026-11-20 定案）：
                                    # 短唇段沿端段方向延长
                                    # 到最小成图长度 5.6 m
                                    # （≈1.4 mm）再画。
                                    _ext = (5.6 - _len) / 2.0
                                    _p0 = np.array(_pts[0],
                                                   dtype=float)
                                    _p1 = np.array(_pts[1],
                                                   dtype=float)
                                    _q0 = np.array(_pts[-1],
                                                   dtype=float)
                                    _q1 = np.array(_pts[-2],
                                                   dtype=float)
                                    _d0 = _p0 - _p1
                                    _d1 = _q0 - _q1
                                    _n0 = float(np.hypot(
                                        *_d0))
                                    _n1 = float(np.hypot(
                                        *_d1))
                                    if _n0 > 1e-6 and \
                                            _n1 > 1e-6:
                                        _pts = [
                                            tuple(_p0 + _d0
                                                  / _n0
                                                  * _ext)
                                        ] + _pts + [
                                            tuple(_q0 + _d1
                                                  / _n1
                                                  * _ext)
                                        ]
                                _dr_m = float(np.mean(
                                    [_kept[_k] for _k in _run]))
                                # 分级用唇段自身落差（审
                                # 计 P-1 修正，2026-11-
                                # 20）：T-3 是逐边判据——
                                # 整台面最大落差 _dh_max
                                # 会把低侧唇段误升 104；
                                # _dh_max 只留作台面级
                                # 注记，不再参与分级。
                                if abs(_dr_m) > 1.0:
                                    # 104：齿须朝下坡。外低
                                    # （drop>0）沿环向（外侧
                                    # 在行进右侧）；外高（切
                                    # 边）反向，齿朝平台内。
                                    if _dr_m < 0:
                                        _pts = _pts[::-1]
                                    _bench_bank_lines.append(
                                        _pts)
                                    _bt_bank += 1
                                    _bc["drawn"] = True
                                else:
                                    # 105.2 边线落图（2026-
                                    # 11-20 定案更新：人工地
                                    # 貌不能忽略——0.5–1.0 m
                                    # 唇段经上文最小长度归
                                    # 并/延长后入平台边线通
                                    # 道成线，不再整类不
                                    # 画；2026-11-19「碎细黑
                                    # 线去掉」的病根是碎段
                                    # 化、由最小长度消解）。
                                    _bench_edge_lines.append(
                                        _pts)
                                    _bt_edge += 1
                    if _bt_edge or _bt_bank or _bt_face:
                        print(f"  综合：台面落图 土坎(104) "
                              f"{_bt_bank} 段、铺装台面 "
                              f"{_bt_face} 处；105.2 边线 "
                              f"{_bt_edge} 段落图（最小长度"
                              f"归并，人工地貌不忽略，"
                              f"2026-11-20 定案）")
                    if _bt_short:
                        print(f"  综合：短唇段 {_bt_short} 段"
                              f"（<2.4 m、DTM 采样不足，未"
                              f"落图、转实勘核实，P-2）")
                        # 实勘项在 build_survey_items 之后
                        # 由 _short_lips 统一汇入（该列表
                        # 在此处尚不存在）。
                    # 路径尽头平盘（综合判断，2026-11-19）：
                    # 观景丘圆盘平台的取证结论是「任何单一
                    # 数据源都没有」——但证据链合起来是强
                    # 的：步行线在丘顶收束/终止（观景语义）
                    # ＋DTM 丘顶有人工整平的平盘（坡度骤降
                    # 的肩部）＋成图先例在此画铺开面＋公园
                    # 观景点必有铺装平台的制图常识。判据落
                    # 成机制：步行线真尽头（3 m 内无他线顶
                    # 点）14 m 内搜最平盘心，盘内平均坡度
                    # ≤0.075 且高差 ≤1.8 m 者，按铺装圆盘
                    # （r=6.5 m）落图＋实勘核实。郊野帧不
                    # 启用（天然空地同形、无观景语义）。
                    try:
                        if not _wild:
                            _gz, _gx2 = np.gradient(
                                _fgrid, _fdy, _fdx)
                            _sgrid = np.hypot(_gx2, _gz)

                            def _arr_at(_arr, _x, _y):
                                _fi = (_x - _fxs[0]) / _fdx
                                _fj = (_y - _fys[0]) / _fdy
                                _i0 = int(np.floor(_fi))
                                _j0 = int(np.floor(_fj))
                                if _i0 < 0 or _j0 < 0 or \
                                        _i0 + 1 >= len(_fxs) \
                                        or _j0 + 1 >= len(
                                            _fys):
                                    return None
                                _tx = _fi - _i0
                                _ty = _fj - _j0
                                _v = [_arr[_j0, _i0],
                                      _arr[_j0, _i0 + 1],
                                      _arr[_j0 + 1, _i0],
                                      _arr[_j0 + 1, _i0 + 1]]
                                if not np.all(np.isfinite(_v)):
                                    return None
                                return float(
                                    (_v[0] * (1 - _tx)
                                     + _v[1] * _tx) * (1 - _ty)
                                    + (_v[2] * (1 - _tx)
                                       + _v[3] * _tx) * _ty)

                            _walk = [(_h, _cs)
                                     for _h, _cs in roads
                                     if _h in ("footway", "path",
                                               "pedestrian",
                                               "steps",
                                               "cycleway")
                                     and len(_cs) >= 2]
                            _vall = []
                            _vlid = []
                            for _li, (_h, _cs) in \
                                    enumerate(_walk):
                                for _p in _cs:
                                    _vall.append(_p)
                                    _vlid.append(_li)
                            _vall = np.array(_vall)
                            _vlid = np.array(_vlid)
                            _ends = []
                            for _li, (_h, _cs) in \
                                    enumerate(_walk):
                                for _ep in (_cs[0], _cs[-1]):
                                    _d2 = ((_vall[:, 0]
                                            - _ep[0]) ** 2
                                           + (_vall[:, 1]
                                              - _ep[1]) ** 2)
                                    _near = (_d2 <= 9.0) \
                                        & (_vlid != _li)
                                    if not _near.any():
                                        _ends.append(_ep)
                            _ring = [(0.0, 0.0)] + [
                                (6.0 * np.cos(_a),
                                 6.0 * np.sin(_a))
                                for _a in np.linspace(
                                    0, 2 * np.pi, 10,
                                    endpoint=False)] + [
                                (3.0 * np.cos(_a),
                                 3.0 * np.sin(_a))
                                for _a in np.linspace(
                                    0.5, 2 * np.pi + 0.5, 6,
                                    endpoint=False)]
                            for _ep in _ends:
                                _best = None
                                for _ox in range(-12, 13, 3):
                                    for _oy in range(
                                            -12, 13, 3):
                                        _cx = _ep[0] + _ox
                                        _cy = _ep[1] + _oy
                                        _ss = []
                                        _zz = []
                                        for _rx, _ry in _ring:
                                            _bsv = _arr_at(
                                                _sgrid,
                                                _cx + _rx,
                                                _cy + _ry)
                                            _zv = _arr_at(
                                                _fgrid,
                                                _cx + _rx,
                                                _cy + _ry)
                                            if _bsv is None or \
                                                    _zv is None:
                                                _ss = None
                                                break
                                            _ss.append(_bsv)
                                            _zz.append(_zv)
                                        if _ss is None:
                                            continue
                                        _ms = float(
                                            np.mean(_ss))
                                        _zr = max(_zz) - min(_zz)
                                        if _best is None or \
                                                _ms < _best[0]:
                                            _best = (_ms, _zr,
                                                     _cx, _cy)
                                if _best is None:
                                    continue
                                _ms, _zr, _cx, _cy = _best
                                if _ms > 0.075 or _zr > 1.8:
                                    continue
                                from shapely.geometry \
                                    import Point as _PPt
                                _disc = _PPt(_cx, _cy).buffer(
                                    6.5, resolution=24)
                                if _paved_pre is not None \
                                        and _disc.intersection(
                                            _paved_pre).area \
                                        > 0.1 * _disc.area:
                                    continue
                                if abs(_ep[0]) > half_w - 20.0 \
                                        or abs(_ep[1]) \
                                        > half_h - 20.0:
                                    continue   # 框边截断假尽头
                                _czv = _arr_at(_fgrid, _cx, _cy)
                                _rim = []
                                for _ra in np.linspace(
                                        0, 2 * np.pi, 8,
                                        endpoint=False):
                                    _rv = _arr_at(
                                        _fgrid,
                                        _cx + 10.5 * np.cos(_ra),
                                        _cy + 10.5 * np.sin(_ra))
                                    if _rv is not None:
                                        _rim.append(_rv)
                                if _czv is not None and _rim \
                                        and float(np.mean(_rim)) \
                                        > _czv + 0.3:
                                    continue   # 洼地平盘，非观景肩
                                if any(_disc.centroid.distance(
                                        _pd.centroid) < 15.0
                                        for _pd in _pads):
                                    continue
                                if len(_pads) >= 6:
                                    continue
                                areas.append(("paved", _disc))
                                org_meta["area_meta"].append({
                                    "evidence": "路径尽头平盘"
                                        "（DTM 平盘＋路径终止"
                                        "＋观景语义综合判断，"
                                        "待实勘核实）",
                                    "confidence": "medium",
                                    "key": "viewpoint_pad"})
                                _pads.append(_disc)
                            if _pads:
                                print(f"  综合：路径尽头平盘落图 "
                                      f"{len(_pads)} 处（观景平台"
                                      f"类，综合判断，待实勘核实）")
                    except Exception as _pe:
                        print(f"  综合：平盘判断跳过（{_pe}）")
                except Exception as _be:
                    print(f"  综合：台面落图跳过（{_be}）")
                # 平面吸收则（v6.48 合并批次，Lijian
                # 2026-11-18 红线批注「红线都是不必要的
                # 路」）：DTM 大平面若落在建成语境（面内
                # 有建筑，或与既有铺装面相交 ≥4%），即按
                # 铺装平面落图——平面本身即通行面，面内
                # 的 footway/path/service/pedestrian 线
                # 路（≥90% 落在面内者）取消线绘、并入平
                # 面；台阶、穿越干道不在此列。仅 sprint。
                if style == "sprint":
                    from shapely.ops import unary_union as _uu
                    _paved_u = _uu([p for k, p in areas
                                    if k == "paved"]) \
                        if any(k == "paved" for k, _ in areas) \
                        else None
                    # 吸收前路网快照：环内绿岛按完整路网找
                    # 环——v6.50 融合把环路吸收进平面后，现
                    # 行 roads 里环已消失、水滴岛随之丢失
                    # （9→7 实测），绿岛判据改读此快照。
                    _roads_pre = list(roads)
                    # 通路豁免用（r92，Lijian 点名山顶两
                    # 条路「残碎看不出来」）：建筑 12 m 邻
                    # 域并集——路段端点落入者是建筑的进出
                    # 通道（餐厅 access 路实证），不是平面
                    # 内部纹理，吸收则不适用。
                    try:
                        _bld_u = _uu(list(buildings)).buffer(
                            12.0) if buildings else None
                    except Exception:
                        _bld_u = None
                    _planes_drawn, _absorbed = 0, 0
                    _fused_n = 0
                    # v6.49 停车场画法通则：平面提取下调至
                    # 300 m²（喷泉花园逐级小平台）；密度门
                    # 按 3 m 邻接计（平面贴着建筑/铺装即建
                    # 成语境——山顶平台本体少有建筑落面内，
                    # v6.48 口径下喷泉/环路一带整片漏检）；
                    # 通过门的平面再按 ≤9 m 缝合并（环路/
                    # 步道切开的同一铺装系统并回一个面，
                    # 路在面上同色成带、只剩套边——圈 4
                    # 「平面和路的合并」）。
                    _acc = []
                    # 建成邻接裁剪（v6.49 二修）：山顶平台的
                    # 平坦面经缓坡鞍部与全园连成 40 ha 巨型
                    # 连通面，整面门（≤3 ha＋密度）永远拒收
                    # ——平台由此漏检（v6.49 首渲实测）。改
                    # 双路接受：甲）平面与「建筑∪既有铺装∪
                    # 车行道」15 m 邻域的交片 ≥300 m²、且交
                    # 片 3 m 内贴建筑或既有铺装者落图（巨
                    # 面只取建成邻接部分；远离建筑/铺装的
                    # 路旁草坪不误涂）；乙）≤3 ha 整面过旧
                    # 密度门（建筑＋既有铺装 ≥3%，v6.48
                    # 口径，防缓坡巨面擦一栋楼整面涂装）。
                    _veh = [LineString(_cs)
                            for (_hw, _cs) in roads
                            if _hw in ("motorway", "trunk",
                                       "primary", "secondary",
                                       "tertiary", "residential",
                                       "unclassified",
                                       "living_street", "service",
                                       "pedestrian")
                            and len(_cs) >= 2]
                    _bp = list(buildings) + (
                        [p for k, p in areas if k == "paved"])
                    _near = _uu(
                        _bp + [_v.buffer(3.0)
                               for _v in _veh]).buffer(15.0)
                    _touch = _uu(_bp).buffer(3.0) if _bp \
                        else None
                    for _pl in _gen.extract_planes(
                            *_fine2, min_area=300.0):
                        _pp = _pl["poly"]
                        # 路径甲只对 ≤6 ha 的源面启用：63 ha
                        # 级全域缓坡连通面的邻接片会沿每条街
                        # 涂出路旁带（v6.49 首渲实测教训），
                        # 那类面不是铺装系统的一部分。
                        if _pp.area <= 60000:
                            for _q in _gen._polygonal_parts(
                                    _pp.intersection(_near)):
                                if _q.area >= 300.0 and (
                                        _touch is None
                                        or _q.intersects(_touch)):
                                    _acc.append(_q)
                        if _pp.area > 30000:
                            continue
                        _ppb = _pp.buffer(3.0)
                        _b_area = sum(
                            _ppb.intersection(_b).area
                            for _b in buildings)
                        _pf = (_ppb.intersection(_paved_u).area
                               / _pp.area) if _paved_u else 0.0
                        _dens = (_b_area / _pp.area) + _pf
                        if _dens < 0.03:
                            continue
                        _acc.append(_pp)
                    if _acc:
                        # 平面融合（v6.50，Lijian 2026-11-18
                        # 19:02 红圈：「红圈位置应该和广场融
                        # 合」）：接受面只是铺装系统的平坦核，
                        # 系统边缘的路缘、环路内衬、被平面与
                        # 道路夹住的开阔地条带仍是黄/白，与广
                        # 场割裂。融合口径：以接受面外扩 10 m
                        # 为系统包络，非铺装面（开阔/公园/植
                        # 被/沙/裸岩，≤2 ha）若 ≥75% 落在包络
                        # 内且贴硬网络（原生铺装/建筑/任一道路
                        # 4 m 带），其包络内部分并入平面——
                        # 广场与环路、路缘一次成面。
                        try:
                            _env = _uu(_acc).buffer(10.0)
                            _hard = list(buildings)
                            if _paved_u is not None:
                                _hard.append(_paved_u)
                            _hard += [LineString(_cs).buffer(4.0)
                                      for (_h, _cs) in roads
                                      if len(_cs) >= 2]
                            _hard_u = _uu(_hard) if _hard else None
                            if _hard_u is not None:
                                _fuse = []
                                # 贴面门：夹缝面必须贴接受面
                                # （≤2 m）——环内绿岛的底面隔着
                                # 环路（≈6 m）不许被融合吞掉
                                # （v6.50 首跑绿岛 9→7 的教训）。
                                _acc_near = _uu(_acc).buffer(2.0)
                                for _k, _p in areas:
                                    if _k not in (
                                            "open", "park",
                                            "forest", "veg_slow",
                                            "veg_walk", "veg_fight",
                                            "sand", "bare_rock") \
                                            or _p.area > 20000.0:
                                        continue
                                    _in = _p.intersection(_env)
                                    if _in.area >= 0.75 * _p.area \
                                            and _p.intersects(
                                                _hard_u) \
                                            and _p.intersects(
                                                _acc_near):
                                        for _q in \
                                                _gen._polygonal_parts(
                                                    _in):
                                            if _q.area >= 100.0:
                                                _fuse.append(_q)
                                if _fuse:
                                    _acc = _acc + _fuse
                                    print(f"  综合：平面融合 "
                                          f"{len(_fuse)} 片夹缝"
                                          "面并入广场系统"
                                          "（v6.50）")
                            # 路带并入：两端都落在系统包络内、
                            # 且贴接受面的路段，其路带（中心
                            # 线外扩 4 m）并入平面——环路与沿
                            # 广场边走的路不再以独立带压在广
                            # 场边上，吸收段随即按新平面全覆盖
                            # 取消（同红圈口径）。两端在包络外
                            # 的穿越路不并入。
                            _strips = []
                            _acc_u = _uu(_acc)
                            for (_h, _cs) in roads:
                                if len(_cs) < 2:
                                    continue
                                _ls = LineString(_cs)
                                if _env.covers(
                                        Point(_ls.coords[0])) \
                                        and _env.covers(
                                            Point(
                                                _ls.coords[-1])) \
                                        and _ls.intersects(
                                            _acc_u.buffer(3.0)):
                                    _strips.append(
                                        _ls.buffer(4.0))
                            if _strips:
                                _acc.append(_uu(_strips))
                                print(f"  综合：平面融合 "
                                      f"{len(_strips)} 段路带"
                                      "并入广场系统（v6.50）")
                        except Exception as _e:
                            print(f"  综合：平面融合跳过（{_e}）")
                        _merged = _uu(
                            [_p.buffer(4.5) for _p in _acc])
                        # 合并后单面 >6 ha 必为蔓延伪影（真铺
                        # 装系统无此量级），整面剔除；追加
                        # areas 同步追加 area_meta（证据链入
                        # 册）。
                        _acc = [_q.buffer(-4.5)
                                for _q in _gen._polygonal_parts(
                                    _merged)
                                if 250.0 <= _q.buffer(-4.5).area
                                <= 60000.0]
                    # 影像第二证人（v6.51，实验裁决：真广场
                    # 影像铺装 0.69 vs 草坪/林地对照 0.00）：
                    # 接受面影像铺装度 ≥0.50 证据升级；
                    # <0.20 的 DTM 与影像双源冲突——不落
                    # 图，转实勘项（双源一致才落图的口径）；
                    # 中间带维持 DTM 判定并记录分数。影像
                    # 不可用时整段跳过、口径不变。
                    _plane_notes = {}
                    if _acc and _ortho is not None and _ortho.ok:
                        _kept_acc = []
                        for _pp in _acc:
                            _pf = _ortho.paved_fraction(_pp)
                            if _pf is None:
                                _kept_acc.append(_pp)
                            elif _pf >= 0.50:
                                _plane_notes[id(_pp)] = (
                                    f"；影像核证铺装度 "
                                    f"{_pf:.2f}（双源一致）")
                                _kept_acc.append(_pp)
                            elif _pf < 0.20:
                                _demoted_planes.append(
                                    (_pp, _pf))
                            else:
                                _plane_notes[id(_pp)] = (
                                    f"；影像铺装度 {_pf:.2f}"
                                    f"（中间带，维持 DTM 判定）")
                                _kept_acc.append(_pp)
                        if _demoted_planes:
                            print(f"  影像：平面第二证人否决 "
                                  f"{len(_demoted_planes)} 面"
                                  f"（铺装度 <0.20，转实勘项）")
                        _acc = _kept_acc
                    for _pp in _acc:
                        # v6.53（QE 临摹二轮，Lijian
                        # 2026-11-19「道路和平面融合还是有
                        # 问题」）：DTM 栅格边界带 1–3 m 锯
                        # 齿阶，平面轮廓描边后在图上是黑色
                        # 细折线，与道路交界处最扎眼——落
                        # 图前统一平滑（漂移上限 3 m、面积
                        # 守卫 ±15%，失败回退原面）。
                        try:
                            _ps = _gen._smooth_one_poly(
                                _pp, 1.5, 3.0)
                            if (_ps is not None
                                    and not _ps.is_empty
                                    and _ps.is_valid
                                    and 0.85 <= _ps.area
                                    / max(_pp.area, 1e-9)
                                    <= 1.15):
                                _pp = _ps
                        except Exception:
                            pass
                        areas.append(("paved", _pp))
                        org_meta["area_meta"].append({
                            "evidence": "建成平面（DTM 平坦面"
                                        "＋建成邻接，停车场画法）"
                                        + _plane_notes.get(
                                            id(_pp), ""),
                            "confidence": "medium",
                            "key": "built_plane"})
                        _planes_drawn += 1
                        _nr, _nm = [], []
                        _fuse_bands = []
                        _other_lines = [
                            (tuple(_cs2), LineString(_cs2))
                            for (_hw2, _cs2) in roads
                            if len(_cs2) >= 2]
                        # 吸收类：步行类＋台阶恒吸收（广场内
                        # 台阶是广场的级差、不是独立线，v6.50
                        # 红圈口径）；车行类仅对 ≥5000 m² 的
                        # 真铺装系统吸收（环路/场内道与广场
                        # 成面），小街面不吞城市街道——穿越
                        # 保护（长段两端在外）对所有类不变。
                        _abs_cls = ("footway", "path", "service",
                                    "pedestrian", "steps")
                        if _pp.area >= 5000.0:
                            _abs_cls = _abs_cls + (
                                "residential", "unclassified",
                                "living_street", "cycleway",
                                "track")
                        for (_hw, _cs), _m in zip(
                                roads, org_meta["road_meta"]):
                            if _hw in _abs_cls:
                                _ls = LineString(_cs)
                                # 穿越保护：长段且两端伸出面
                                # 外者是穿越干道，不吸收；闭
                                # 合环（环路）按面内论。
                                _ends_in = (
                                    _pp.covers(Point(*_ls.coords[0]))
                                    and _pp.covers(Point(*_ls.coords[-1])))
                                _closed = _ls.coords[0] == \
                                    _ls.coords[-1]
                                # 缘边豁免（r78，圈 1 裁决）：
                                # 贴着平面边缘走的线是环缘交
                                # 通、不是平面内线——吸收后广
                                # 场北缘环路整段消失（QE 山顶
                                # 广场实测，成图有路）。判据：
                                # 线在平面内缩 4 m 后的内部段
                                # 占比 <50% → 贴边，保留。
                                _edge_hug = False
                                try:
                                    _inner = _pp.buffer(-4.0)
                                    if not _inner.is_empty:
                                        _in_len = _ls.intersection(
                                            _pp).length
                                        if _in_len > 0 and \
                                                _ls.intersection(
                                                    _inner).length \
                                                < 0.5 * _in_len:
                                            _edge_hug = True
                                except Exception:
                                    pass
                                # 通路豁免（r92，条文经审
                                # 计 M-3 对齐 r96）：吸收只
                                # 对「两端都在面内（或闭
                                # 合）的纯内部线」成立——
                                # 端点贴建筑/与面外路网相
                                # 连者免于吸收；其中车行
                                # 类转下文通行融合（r96：
                                # 路带并入平面成一个通行
                                # 面），步行类保留线绘。
                                # 旧口径的「≤150 m 一律可
                                # 吸收」把短通路整段吞成
                                # 与平面同色的 tan、只在
                                # 面界处剩碎边——即「残碎
                                # 看不出来」的成因。
                                _bld_end = False
                                if _bld_u is not None:
                                    try:
                                        _bld_end = bool(
                                            _bld_u.covers(
                                                Point(
                                                    *_ls.coords[0]))
                                            or _bld_u.covers(
                                                Point(
                                                    *_ls.coords[-1])))
                                    except Exception:
                                        _bld_end = False
                                # 通行融合（r96，Lijian 定
                                # 案：路不能忽略、路遇广场
                                # 融合成一个平面）：车行类
                                # 道路若与面外路网相连（端
                                # 点落在其它道路线上/与之
                                # 相接）或服务建筑，它是通
                                # 行面的一部分——既不删线
                                # 了事、也不在面上压线，而
                                # 是把路带并入平面：平面沿
                                # 路带伸到连接点，通行面成
                                # 一个整体、外缘统一描边。
                                # 融合类与吸收侧车行类对
                                # 齐（审计 P-5，2026-11-
                                # 20）：tertiary/secondary/
                                # primary 是穿越干道、从
                                # 不在吸收类内，融合亦不
                                # 碰；且融合只对 ≥5000 m²
                                # 真铺装系统成立（与吸收
                                # 同门），小街面不许把路
                                # 带并掉。
                                _veh = _hw in (
                                    "service", "pedestrian",
                                    "residential",
                                    "unclassified",
                                    "living_street", "track",
                                    "cycleway")
                                # 穿越保护（P-5）：两端
                                # 都在面外者是穿越路，即
                                # 使中段 ≥90% 在面内、且
                                # 在面内与他路相接，也不
                                # 融合——至少一端落在面
                                # 内（或闭合）才谈融合。
                                _any_end_in = bool(
                                    _ends_in or _closed
                                    or _pp.covers(
                                        Point(*_ls.coords[0]))
                                    or _pp.covers(
                                        Point(*_ls.coords[-1])))
                                if _veh and _ls.length and \
                                        _pp.area >= 5000.0 and \
                                        _any_end_in and \
                                        not _edge_hug and \
                                        _ls.intersection(
                                            _pp).length \
                                        / _ls.length >= 0.9:
                                    _conn = _bld_end
                                    if not _conn:
                                        _ep0 = Point(
                                            *_ls.coords[0])
                                        _ep1 = Point(
                                            *_ls.coords[-1])
                                        for _ok, _ol in \
                                                _other_lines:
                                            if _ok == tuple(
                                                    _cs):
                                                continue
                                            try:
                                                if min(
                                                        _ep0
                                                        .distance(
                                                            _ol),
                                                        _ep1
                                                        .distance(
                                                            _ol)) \
                                                        <= 3.0 \
                                                        or _ls.touches(
                                                            _ol):
                                                    _conn = True
                                                    break
                                            except Exception:
                                                continue
                                    if _conn:
                                        _fuse_bands.append(
                                            _ls.buffer(
                                                3.25,
                                                cap_style=1))
                                        _fused_n += 1
                                        continue
                                if _ls.length and \
                                        not _edge_hug and \
                                        not _bld_end and \
                                        _ls.intersection(_pp).length / _ls.length >= 0.9 \
                                        and (_ends_in
                                             or _closed):
                                    _absorbed += 1
                                    continue
                            _nr.append((_hw, _cs))
                            _nm.append(_m)
                        roads = _nr
                        org_meta["road_meta"] = _nm
                        if _fuse_bands:
                            try:
                                _fp2 = _pp.union(
                                    _uu(_fuse_bands))
                                for _ai in range(len(areas)):
                                    if areas[_ai][1] is _pp:
                                        areas[_ai] = (
                                            "paved", _fp2)
                                        break
                                _pp = _fp2
                            except Exception:
                                pass
                    if _planes_drawn:
                        print(f"  综合：建成平面落图 "
                              f"{_planes_drawn} 处、平面内线绘"
                              f"取消 {_absorbed} 段（平面吸收则）")
                    if _fused_n:
                        print(f"  综合：通行融合 {_fused_n} 段"
                              f"（车行通路带并入平面、路遇广"
                              f"场成一个平面，r96 定案）")
                    # 环内绿岛（v6.49，圈 4 对照）：车行道闭
                    # 合环围出的小面（150–4000 m²）是环路中
                    # 央绿化带——成图画橄榄绿水滴岛（实测色
                    # ≈#A0B40A，与住宅橄榄同值），旧版留
                    # 白。候选两路：路网多边形化环面＋车行
                    # 类闭合 way 自身围面。覆盖判据只认硬阻
                    # 挡（建筑/水面/铺装/住宅/花坛/工地）：
                    # park/campus 是范围容器不是地表（公园
                    # 让位同理）、环内草坪/植被面正是岛要
                    # 盖印的底——首版把 park 计入覆盖，公园
                    # 内所有环岛被整批误杀（实测教训）。街
                    # 区面多被住宅/建筑覆盖过半，自动排除。
                    try:
                        from shapely.ops import polygonize as _pz
                        from shapely.geometry import Polygon \
                            as _Pg
                        _vset = ("motorway", "trunk", "primary",
                                 "secondary", "tertiary",
                                 "residential", "unclassified",
                                 "living_street", "service",
                                 "pedestrian")
                        _faces = [
                            _f for _f in _pz(
                                [LineString(_cs)
                                 for (_hw, _cs) in _roads_pre
                                 if _hw in _vset
                                 and len(_cs) >= 2])
                            if 150.0 <= _f.area <= 4000.0]
                        for (_hw, _cs) in _roads_pre:
                            if _hw in _vset and len(_cs) >= 4 \
                                    and _cs[0] == _cs[-1]:
                                _cf = _Pg(_cs)
                                if _cf.is_valid and 150.0 <= \
                                        _cf.area <= 4000.0:
                                    _faces.append(_cf)
                        # 铺装阻挡只认 OSM 原生铺装面
                        # （_paved_u，平面追加前快照）：本轮
                        # 追加的 DTM 平面正是岛要盖印的底，
                        # 计入阻挡则环岛被自己的平面误杀
                        # （山顶环路实测）。
                        _cov_u = _uu(
                            [_p for _k, _p in areas
                             if _k in ("water", "residential",
                                       "flowerbed",
                                       "construction", "roof")]
                            + list(buildings)
                            + ([_paved_u] if _paved_u
                               is not None else []))
                        _n_isl = 0
                        for _f in _faces:
                            if _f.intersection(_cov_u).area \
                                    / _f.area > 0.5:
                                continue
                            areas.append(("island", _f))
                            org_meta["area_meta"].append({
                                "evidence": "车行环围合绿岛"
                                            "（路网多边形化）",
                                "confidence": "medium",
                                "key": "road_ring_island"})
                            _n_isl += 1
                        if _n_isl:
                            print(f"  综合：环内绿岛落图 "
                                  f"{_n_isl} 处（车行环围合面，"
                                  "v6.49）")
                    except Exception as _e:
                        print(f"  综合：环内绿岛跳过（{_e}）")
                    # 分叉楔形隔离带（修复批 2026-11-19，图 2
                    # 黄圈取证）：出入口分叉间的草楔由步道/
                    # 小径闭合、不在车行环内，环内绿岛够不
                    # 着——路网多边形化扩到步行类闭合、面
                    # 积下限降到 40 m²，须同时满足：周界
                    # ≥45% 贴车行带（防公园内步道环草坪误
                    # 报成岛）、硬阻挡覆盖 ≤50%（同环岛口
                    # 径）、影像植被占比 ≥45%（隔离带是草/
                    # 树面，铺装楔归影像铺装斑块通道）。
                    try:
                        if _wild:
                            raise RuntimeError(
                                "郊野帧语境门")
                        from shapely.ops import polygonize \
                            as _pz2
                        _faces2 = [
                            _f for _f in _pz2(
                                [LineString(_cs)
                                 for (_hw, _cs) in _roads_pre
                                 if len(_cs) >= 2])
                            if 40.0 <= _f.area <= 4000.0]
                        _veh_u = _uu(
                            [LineString(_cs).buffer(2.6)
                             for (_hw, _cs) in _roads_pre
                             if _hw in _vset and len(_cs) >= 2])
                        _isl_u = _uu(
                            [_p for _k, _p in areas
                             if _k == "island"]) \
                            if any(_k == "island"
                                   for _k, _p in areas) else None
                        _n_w = 0
                        for _f in _faces2:
                            if _isl_u is not None and \
                                    _f.intersection(
                                        _isl_u).area \
                                    > 0.5 * _f.area:
                                continue
                            if _f.intersection(_cov_u).area \
                                    / _f.area > 0.5:
                                continue
                            _per = _f.boundary.length
                            if not _per:
                                continue
                            if _f.boundary.intersection(
                                    _veh_u).length / _per \
                                    < 0.45:
                                continue
                            if _ortho is not None \
                                    and _ortho.ok:
                                _vf = _ortho.veg_fraction(_f)
                                if _vf is not None \
                                        and _vf < 0.45:
                                    continue
                            areas.append(("island", _f))
                            org_meta["area_meta"].append({
                                "evidence": "分叉楔形隔离带"
                                            "（路网多边形化＋"
                                            "影像植被验证）",
                                "confidence": "medium",
                                "key": "road_fork_wedge"})
                            _n_w += 1
                        if _n_w:
                            print(f"  综合：分叉隔离带落图 "
                                  f"{_n_w} 处（开放分叉楔形"
                                  f"面，修复批）")
                    except Exception as _e:
                        print(f"  综合：分叉隔离带跳过（{_e}）")
                    # 长椅簇台地＋观景台地（v6.50，圈 1/2/3
                    # 对照，Lijian 2026-11-18 19:00：「有几个
                    # 圆形地貌是放长椅的」）：成图把成簇长椅
                    # 坐落的圆形台地画成铺装圆盘（雕塑台地、
                    # 入口长椅台地），我们此前全缺——OSM 只
                    # 有长椅点、没有台地面数据，台地须由长椅
                    # 簇＋路网形态推断。口径：①单椅不上图
                    # （2026-11-16 裁定不变）；②≥2 椅成簇
                    # （间距 ≤8 m）且簇心贴路（≤12 m）→ 簇
                    # 凸包外扩 3 m 为铺装台地（过小者取 r=4 m
                    # 圆盘）；③landmark（雕塑/纪念物）15 m
                    # 内有长椅且 8 m 内有路 → 以地标为心
                    # r=5 m 圆盘（观景台地）。以 paved 追加、
                    # meta 同步（防公园让位截断，同平面口径）。
                    try:
                        from shapely.geometry import (
                            MultiPoint as _MPt)
                        from collections import Counter as _Ctr
                        _bpts = [(x, y) for (x, y, _k)
                                 in points if _k == "bench"]
                        _par = list(range(len(_bpts)))

                        def _find(_i):
                            while _par[_i] != _i:
                                _par[_i] = _par[_par[_i]]
                                _i = _par[_i]
                            return _i

                        for _i in range(len(_bpts)):
                            for _j in range(_i + 1, len(_bpts)):
                                _dx = _bpts[_i][0] - _bpts[_j][0]
                                _dy = _bpts[_i][1] - _bpts[_j][1]
                                if _dx * _dx + _dy * _dy <= 64.0:
                                    _ri, _rj = _find(_i), _find(_j)
                                    if _ri != _rj:
                                        _par[_ri] = _rj
                        _clusters = {}
                        for _i, _bp2 in enumerate(_bpts):
                            _clusters.setdefault(
                                _find(_i), []).append(_bp2)
                        _plin = [LineString(_cs)
                                 for (_h, _cs) in roads
                                 if _h in ("footway", "path",
                                           "cycleway", "steps",
                                           "pedestrian")
                                 and len(_cs) >= 2]
                        _pu2 = _uu(_plin) if _plin else None
                        _pads = []
                        for _cl in _clusters.values():
                            if len(_cl) < 2:
                                continue
                            _cx = sum(p[0] for p in _cl) / len(_cl)
                            _cy = sum(p[1] for p in _cl) / len(_cl)
                            if _pu2 is not None and _pu2.distance(
                                    Point(_cx, _cy)) > 12.0:
                                continue
                            _pad = _MPt(_cl).convex_hull.buffer(3.0)
                            if _pad.area < 50.0:
                                _pad = Point(_cx, _cy).buffer(4.0)
                            _pads.append(_pad)
                        # 观景台地口径（v6.50 实测修正）：
                        # 路网死端判据在 OSM 分段下不稳（支路
                        # 末端常与他线共点）——改 landmark 本
                        # 人口径：地标 15 m 内有长椅且 8 m 内
                        # 有路 → 以地标为心 r=5 m 圆盘。QE
                        # 全幅实测仅「Love in the Rain」一处
                        # 命中，其余雕塑（无椅/离路）不误报。
                        for (x, y, _k) in points:
                            if _k != "landmark":
                                continue
                            _nb = any(
                                (x - _bx) ** 2 + (y - _by) ** 2
                                <= 225.0 for (_bx, _by) in _bpts)
                            if _nb and (_pu2 is None
                                        or _pu2.distance(
                                            Point(x, y)) <= 8.0):
                                _pads.append(
                                    Point(x, y).buffer(5.0))
                        _n_pad = 0
                        for _pd in _pads:
                            for _q in _gen._polygonal_parts(_pd):
                                areas.append(("paved", _q))
                                org_meta["area_meta"].append({
                                    "evidence": "长椅簇/观景台地"
                                                "（长椅点簇＋路网"
                                                "死端推断）",
                                    "confidence": "medium",
                                    "key": "bench_terrace"})
                                _n_pad += 1
                        if _n_pad:
                            print(f"  综合：长椅台地落图 "
                                  f"{_n_pad} 处（长椅簇/观景"
                                  "台地推断，v6.50）")
                    except Exception as _e:
                        print(f"  综合：长椅台地跳过（{_e}）")
                    # 有台阶的平台（v6.50，Lijian 2026-11-18
                    # 19:05 红圈：喷泉南台地「是有台阶的平
                    # 台」）：台面候选落在已落图铺装平面内
                    # 的，是广场系统的层级台地（设计地物），
                    # 其轮廓画为平台边线（黑细线）——台阶的
                    # 存在由此上图。平面之外的候选仍只立项
                    # （「台面先不落图」裁定限野外推断台地，
                    # 不变）。候选取收紧前全集（收紧剔掉的
                    # 「铺装边缘」正是这类设计台地）。
                    try:
                        _pl = [_p for _k, _p in areas
                               if _k == "paved"]
                        if _pl and _bench_all:
                            _pl_u = _uu(_pl)
                            _n_inp = 0
                            for _bc in _bench_all:
                                _bp = _bc["poly"]
                                if not (60.0 <= _bc["area"]
                                        <= 2000.0):
                                    continue
                                if _bc["area"] >= 0.8 * _pl_u.area:
                                    continue
                                if _bp.intersection(
                                        _pl_u).area >= \
                                        0.6 * _bc["area"]:
                                    # 候选多边形是 2 m 栅格
                                    # 轮廓，直接画是台阶锯齿
                                    # 线——先过平滑口径
                                    # （generalisation 的面平
                                    # 滑：抽稀＋Chaikin＋漂移
                                    # 守卫）再取外环。
                                    for _q in \
                                            _gen._polygonal_parts(
                                                _gen._smooth_one_poly(
                                                    _bp, 1.0, 2.0)):
                                        platform_edges.append(
                                            list(_q.exterior
                                                 .coords))
                                        _n_inp += 1
                            if _n_inp:
                                print(f"  综合：台阶平台边线 "
                                      f"{_n_inp} 处"
                                      "（平面内台面落图，"
                                      "v6.50）")
                    except Exception as _e:
                        print(f"  综合：台阶平台跳过（{_e}）")
        except Exception as _e:
            print(f"  综合：台面/台阶推断跳过（{_e}）")

    # 道路双轴分类 + 连接语法（v6.37）：定级在综合阶段完
    # 成——每段路一条记录（六字段：实际宽度/路面材质/车
    # 辆通行条件/路迹明显程度/路口清晰程度/桥梁及过溪），
    # 符号按 ISOM（林地）/ISSprOM（短距离）双轴体系定，
    # 两套严格分开；绘制计划含虚线相位（路口接合/桥划居
    # 中）与无桥过溪断点。road_levels/road_widths 保留为
    # 派生兼容量（.omap 回退映射、质检计数、台阶宽度）。
    # v6.44 几何预处理（QE 红圈 R4/R7）：台阶段合并成段、
    # 广场微段网综合为铺装面——须在定级之前（被综合掉的
    # 段不进定级/核查口径，广场面进 areas 走 501 面渲染）。
    # 后勤车道省略（修复批 3，2026-11-19 线状显著性）：
    # service=driveway 且 access=no/private 是物业内部
    # 后勤通道、非选手路线——成图省略（QE 餐厅东后勤
    # 车道实证：与步道串成一条粗黑弧误导读图）。在
    # prepare_roads 之前剔除，roads/meta 保持对齐。
    _rm0 = org_meta["road_meta"]
    _keep_i = [i for i, m in enumerate(_rm0)
               if not (m.get("highway") == "service"
                       and m.get("service") == "driveway"
                       and m.get("access") in ("no", "private")
                       and m.get("foot") not in ("yes",
                                                 "designated")
                       and m.get("bicycle") not in ("yes",
                                                    "designated"))]
    if len(_keep_i) < len(_rm0):
        print(f"  线状显著性：后勤车道（access=no/private）"
              f"省略 {len(_rm0) - len(_keep_i)} 段")
        roads = [roads[i] for i in _keep_i]
        org_meta["road_meta"] = [_rm0[i] for i in _keep_i]
    roads, org_meta["road_meta"], _prep_stats = \
        _gen.prepare_roads(roads, org_meta["road_meta"],
                           areas, style)
    if _prep_stats["steps_merged"] or _prep_stats["plazas"]:
        print(f"  综合：台阶成段合并 {_prep_stats['steps_merged']} 段"
              f"、广场综合 {_prep_stats['plazas']} 处"
              f"（删内段 {_prep_stats['plaza_dropped']}、"
              f"裁穿越段 {_prep_stats['plaza_clipped']}）")
    # 平面内岛提取（v6.54 临摹三轮，Lijian「广场上地貌
    # 消失」）：OSM 广场只有一整片沥青面，内部花坛/草坪
    # 岛不在数据里、被平面吞掉——用正射影像在已落图
    # 铺装面（≥2500 m²）内提取非铺装岛（花坛/草坪），
    # 与已有面状地物重叠过半的跳过（OSM 已有者为准）。
    # 影像只能证有：每岛记入实勘清单核验。
    if _ortho is not None and _ortho.ok:
        try:
            _pl_big = [_p for _k, _p in areas
                       if _k == "paved" and _p.area >= 2500.0]
            # 重叠跳过只认具体地物面（花园/林地/水面/
            # 植被面 = OSM 已画者）；"park" 是公园范围
            # 底图、不是具体地物——r18 调试实证：山顶
            # 平面提取 46 岛、喷泉场与圆顶北环带诸岛
            # 全部因与 park 底面重叠 ≥50% 被误杀。
            # r82 收窄：生成植被面（forest/veg_*）不再
            # 算「已有」——山顶平面实测提取 57 岛、55
            # 岛被生成绿面压住误杀（种床的影像读法比
            #  fringe 绿面更具体，岛以小面后画叠上即
            # 可）；只认硬地物（花园/花坛/水面/屋面）。
            _exist = [_p for _k, _p in areas
                      if _k in ("garden", "flowerbed",
                                "water", "roof")]
            _exist_u = _uu(_exist) if _exist else None
            _isl_n = 0
            if os.environ.get("ORIMAP_DEBUG_ISLANDS"):
                for _k2, _p2 in areas:
                    if _k2 == "paved" and _p2.area >= 800.0:
                        _c2 = _p2.centroid
                        print(f"  [岛调试] 铺装面 "
                              f"{_p2.area:.0f} m² "
                              f"@({_c2.x:.0f},{_c2.y:.0f})"
                              f" 达标={_p2.area >= 2500.0}")
            _seen_pl = set()
            for _pb in _pl_big:
                # 同一平面被组织/合成两路各存一份时只
                # 处理一次（r82 实测山顶平面双处理、
                # 同岛重复落图）。
                _pk = (round(_pb.area), round(_pb.centroid.x),
                       round(_pb.centroid.y))
                if _pk in _seen_pl:
                    continue
                _seen_pl.add(_pk)
                _dbg_isl = _ortho.interior_islands(_pb)
                _p_isl = []
                _dbg_skip = 0
                if os.environ.get("ORIMAP_DEBUG_ISLANDS"):
                    _pc = _pb.centroid
                    print(f"  [岛调试] 平面 {_pb.area:.0f} m² "
                          f"@({_pc.x:.0f},{_pc.y:.0f}) 提取 "
                          f"{len(_dbg_isl)} 岛")
                for _ip, _hint, _mb in _dbg_isl:
                    if _exist_u is not None and \
                            _ip.intersection(
                                _exist_u).area \
                            >= 0.5 * _ip.area:
                        _dbg_skip += 1
                        if os.environ.get(
                                "ORIMAP_DEBUG_ISLANDS"):
                            _ic = _ip.centroid
                            print(f"  [岛调试] 跳过 岛 "
                                  f"{_ip.area:.0f} m² "
                                  f"@({_ic.x:.0f},{_ic.y:.0f})"
                                  f" hint={_hint}（重叠≥50%）")
                        continue
                    try:
                        _is = _gen._smooth_one_poly(
                            _ip, 0.8, 2.0)
                        if _is is not None \
                                and not _is.is_empty \
                                and _is.is_valid:
                            _ip = _is
                    except Exception:
                        pass
                    _p_isl.append((_ip, _hint))
                # 岛选画（r92，Lijian「山顶广场太乱」）：
                # 大平面上的小岛多是影像纹理碎片，成图
                # 山顶只有几块成形的床——<60 m² 撤除；
                # 相距 <4 m 的岛并成一块（一块花坛被影
                # 像纹理切成数块），hint 取交叠最大者。
                _sel_isl = [(_ip, _h) for _ip, _h in _p_isl
                            if _ip.area >= 60.0
                            or (_ip.area >= 15.0
                                and _gen.median_shape(
                                    _ip))]
                # 隔离带形岛（长条种植带）面积小也保
                # 留——人工地物不按尺寸忽略（2026-
                # 11-20 定案）。
                _fin_isl = []
                if _sel_isl:
                    try:
                        _iu = _uu([_ip.buffer(2.0)
                                   for _ip, _h in _sel_isl])
                        for _part in _gen._polygonal_parts(
                                _iu):
                            _part = _part.buffer(-2.0)
                            if _part.is_empty \
                                    or (_part.area < 60.0
                                        and not (
                                            _part.area >= 15.0
                                            and _gen.median_shape(
                                                _part))):
                                continue
                            _bh, _bo = "garden", -1.0
                            for _ip, _h in _sel_isl:
                                _o = _part.intersection(
                                    _ip).area
                                if _o > _bo:
                                    _bo, _bh = _o, _h
                            _fin_isl.append((_part, _bh))
                    except Exception:
                        _fin_isl = list(_sel_isl)
                for _ip, _hint in _fin_isl:
                    areas.append((_hint, _ip))
                    org_meta["area_meta"].append({
                        "evidence": "平面内非铺装岛（Esri 正"
                                    "射影像提取，待实勘核验）",
                        "confidence": "low",
                        "key": "ortho_island"})
                    _ortho_islands.append((_ip, _hint))
                    _isl_n += 1
            if _isl_n:
                print(f"  影像：平面内岛提取 {_isl_n} 处"
                      f"（花坛/草坪，落图＋实勘核验，"
                      f"v6.54）")
        except Exception as _e:
            print(f"  影像：平面内岛提取跳过（{_e}）")
    # 影像全图铺装斑块（修复批 2026-11-19，圈注取证定
    # 案）：路径交汇面、加宽面、圆盘平台在 OSM 只有中
    # 心线、面多边形无源可查——从影像铺装掩膜提连通
    # 域，贴路网或已落图平面者保留（孤立亮斑多为屋顶
    # 亮面/裸岩，不取），扣除已落图铺装后以 paved 追
    # 加。影像只证有：逐个记入实勘清单核验。
    if _ortho is not None and _ortho.ok and not _wild:
        # 语境门（规范 §二＋KEW r25 回归实测）：郊野帧
        # 的林间空地多为天然裸地，影像斑块合成铺装面
        # 会翻错林地格（KEW exact −0.9 pt），郊野帧跳过。
        try:
            _veh_cls = ("motorway", "trunk", "primary",
                        "secondary", "tertiary", "residential",
                        "unclassified", "living_street",
                        "service", "pedestrian")
            _web_parts = []
            for _hw3, _cs3 in _roads_pre:
                if len(_cs3) >= 2:
                    _web_parts.append(LineString(_cs3).buffer(
                        3.2 if _hw3 in _veh_cls else 1.8))
            _paved_now = [_p for _k, _p in areas
                          if _k == "paved"]
            _web_u = _uu(_web_parts + _paved_now) \
                if _web_parts else None
            # 扣除面 = 已落图铺装 ∪ 园艺面（土面类斑块防
            # 误提花坛床芯/花园土面，规范 §四）
            _drawn_parts = _paved_now + [
                _p for _k, _p in areas
                if _k in ("garden", "flowerbed")]
            _drawn_u = _uu(_drawn_parts) if _drawn_parts \
                else None
            _pat_n = 0
            for _pp in _ortho.paved_patches(_web_u, _drawn_u,
                                            min_area=30.0):
                try:
                    _ps = _gen._smooth_one_poly(_pp, 0.8, 2.0)
                    if _ps is not None and not _ps.is_empty \
                            and _ps.is_valid:
                        _pp = _ps
                except Exception:
                    pass
                areas.append(("paved", _pp))
                org_meta["area_meta"].append({
                    "evidence": "影像铺装斑块（Esri 正射影像"
                                "提取，待实勘核验）",
                    "confidence": "low",
                    "key": "ortho_paved_patch"})
                _ortho_patches.append(_pp)
                _pat_n += 1
            if _pat_n:
                print(f"  影像：铺装斑块提取 {_pat_n} 处"
                      f"（交汇面/加宽面类，落图＋实勘核验，"
                      f"修复批）")
        except Exception as _e:
            print(f"  影像：铺装斑块提取跳过（{_e}）")
    # 路网交汇口合成（调整轮 2026-11-19，规范 §二.2）：
    # 路径交汇处的铺开面在影像秋季片上信号碎弱（土丘
    # 交汇口实测：硬表面连通域与路网错位、提取失败），
    # 但路网几何本身就是第一源——≥3 条步行线共享节点
    # 处按节点盘合成路面（半径 4 m），扣除既有铺装/
    # 园艺/水面/建筑后以 paved 落图。成图口径：交汇口
    # 必有铺开面（规则集：通道必画、路口靠端点对位）。
    try:
        if _wild:
            raise RuntimeError("郊野帧语境门")
        from collections import defaultdict as _dd
        from shapely.geometry import Point as _Pt
        _node_lines = [(_hw, _cs) for (_hw, _cs) in _roads_pre
                       if _hw in ("footway", "path", "pedestrian",
                                  "steps", "cycleway")
                       and len(_cs) >= 2]
        _line_geoms = [LineString(_cs)
                       for _hw, _cs in _node_lines]
        # 节点聚簇须带容差：OSM 独立绘制的路径在交汇处
        # 常不共享节点、端点差 1–3 m（r25 土丘交汇口实
        # 测：精确坐标聚簇全漏）。3 m 网格＋3×3 邻域并
        # 集线集，簇心取邻域点质心，再验 ≥3 线在 3 m
        # 内真穿过；近邻重复候选按 6 m 去重。
        _cells = _dd(lambda: ([], set()))
        for _li, (_hw, _cs) in enumerate(_node_lines):
            for _p in _cs:
                _ck = (int(_p[0] // 3.0), int(_p[1] // 3.0))
                _cells[_ck][0].append(_p)
                _cells[_ck][1].add(_li)
        _cand = []
        for (_gx, _gy), (_pts, _lis0) in _cells.items():
            if len(_lis0) < 2:
                continue
            _pts9, _lis9 = [], set()
            for _dx in (-1, 0, 1):
                for _dy in (-1, 0, 1):
                    _e = _cells.get((_gx + _dx, _gy + _dy))
                    if _e:
                        _pts9.extend(_e[0])
                        _lis9 |= _e[1]
            if len(_lis9) < 3:
                continue
            _cx = sum(_p[0] for _p in _pts9) / len(_pts9)
            _cy = sum(_p[1] for _p in _pts9) / len(_pts9)
            _ctr = _Pt(_cx, _cy)
            _thru = sum(1 for _li in _lis9
                        if _line_geoms[_li].distance(_ctr)
                        <= 3.0)
            if _thru < 3:
                continue
            if any(_ctr.distance(_Pt(_ox, _oy)) < 6.0
                   for _ox, _oy in _cand):
                continue
            _cand.append((_cx, _cy))
        _block_u = _uu(
            [_p for _k, _p in areas
             if _k in ("paved", "garden", "flowerbed", "water",
                       "roof")] + list(buildings)) \
            if areas else None
        _apron_raw = [_Pt(_cx, _cy).buffer(4.0)
                      for _cx, _cy in _cand]
        if _apron_raw:
            _ap_u = _uu(_apron_raw)
            if _block_u is not None:
                _ap_u = _ap_u.difference(_block_u)
            _ap_n = 0
            for _q in (_ap_u.geoms if hasattr(_ap_u, "geoms")
                       else [_ap_u]):
                if _q.geom_type == "Polygon" \
                        and _q.area >= 12.0:
                    areas.append(("paved", _q))
                    org_meta["area_meta"].append({
                        "evidence": "路网交汇口合成（≥3 线共"
                                    "享节点盘，待实勘核实）",
                        "confidence": "medium",
                        "key": "junction_apron"})
                    _aprons.append(_q)
                    _ap_n += 1
            if _ap_n:
                print(f"  综合：交汇口铺开面合成 {_ap_n} 处"
                      f"（路网节点，调整轮）")
    except Exception as _e:
        print(f"  综合：交汇口合成跳过（{_e}）")
    road_records = _gen.build_road_records(org_meta["road_meta"],
                                           style=style)
    road_plans = _gen.analyse_road_network(
        road_records, roads, waters_line, bridges, style, scale)
    if os.environ.get("ORIMAP_DEBUG_ROADS"):
        # r101 诊断转储（env 门控，常态零开销）：逐段记录
        # 来源类别/表面/符号/是否线绘，供步道带化问题定位
        # 与帧级统计。
        try:
            import json as _json_r
            _dump_r = []
            for _rec_r, _pl_r, (_hw_r, _cs_r) in zip(
                    road_records, road_plans, roads):
                _dump_r.append({
                    "hw": _hw_r,
                    "surface": _rec_r.get("surface"),
                    "scls": _rec_r.get("surface_class"),
                    "symbol": _rec_r.get("symbol"),
                    "upgraded": bool(_rec_r.get("upgraded")),
                    "as_line": bool(_pl_r.get("as_line")),
                    "width_m": _rec_r.get("width_m"),
                    "basis": _rec_r.get("predict_basis"),
                    "coords": [[round(_x, 1), round(_y, 1)]
                               for _x, _y in _cs_r],
                })
            with open("debug-roads.json", "w") as _f_r:
                _json_r.dump(_dump_r, _f_r)
            print(f"  诊断：道路记录转储 {len(_dump_r)} 段 "
                  f"→ debug-roads.json")
        except Exception as _e_r:
            print(f"  诊断：道路转储失败（{_e_r}）")
    # 双幅路合并（r103，乙组 4）：同名分幅车行道合成
    # 一条整幅带＋走廊内人行道/骑行道吸收（成图口径：
    # 整幅一条带、两条黑边、无中线虚线；逐幅成带＋平
    # 行虚线读作铁路，Lijian 点名）。在计划生成后、其
    # 余一切道路消费之前落。
    try:
        road_records, roads, road_plans, _div_st = \
            _gen.merge_divided_roads(road_records, roads,
                                     road_plans)
        if _div_st["merged"]:
            print(f"  综合：双幅路合并 {_div_st['merged']} 对"
                  f"、走廊内步行/骑行线吸收 "
                  f"{_div_st['absorbed']} 段"
                  f"（整幅成带，r103）：{_div_st['list']}")
        if _div_st.get("wide_median"):
            print(f"  综合：双幅路宽隔离带豁免 "
                  f"{len(_div_st['wide_median'])} 对（隔离带"
                  f"净宽 ≥6 m，成图画双带＋隔离带，不合并，"
                  f"r121）：{_div_st['wide_median']}")
    except Exception as _e:
        print(f"  综合：双幅路合并跳过（{_e}）")
    # 路侧步行线吸收（r104）：贴 501 带走廊的人行道
    # 线整段吸收（成图街道只画一条带、人行道属路
    # 幅不另画线）；双幅合并的走廊吸收是其特例，本
    # 工序推广到全部车行带。
    try:
        road_records, roads, road_plans, _abs2_st = \
            _gen.absorb_roadside_lines(road_records, roads,
                                       road_plans)
        if _abs2_st["absorbed"]:
            print(f"  综合：路侧步行线吸收 "
                  f"{_abs2_st['absorbed']} 段"
                  f"（{_abs2_st['length']:.0f} m，人行道属"
                  f"路幅、成图不另画线，r104）："
                  f"{_abs2_st['list']}")
    except Exception as _e:
        print(f"  综合：路侧步行线吸收跳过（{_e}）")
    road_levels = [r["legacy_level"] for r in road_records]
    road_widths = [r["width_m"] for r in road_records]
    from collections import Counter as _CtrR
    _sym_counts = _CtrR(r["symbol"] for r in road_records)
    _cn = _gen.ROAD_SYMBOL_CN[style]
    print("  综合：道路双轴定级 "
          + "、".join(f"{_cn.get(k, k)} {_sym_counts[k]} 段"
                      for k in sorted(_sym_counts)))
    _dist = _CtrR(r["distinctness"] for r in road_records)
    _vehs = _CtrR(r["vehicle"] for r in road_records)
    _xing = _CtrR(r["crossing"] for r in road_records)
    _wsrc = _CtrR(r["width_src"] for r in road_records)
    print(f"  综合：道路六字段覆盖——宽度（标签 "
          f"{_wsrc.get('tag', 0)}/类别默认 "
          f"{_wsrc.get('class_default', 0)}/未知 "
          f"{_wsrc.get('unknown', 0)}）、车辆条件 "
          + "、".join(f"{k} {v}" for k, v in sorted(_vehs.items()))
          + f"、明显程度（明显 {_dist.get('distinct', 0)}/不明显 "
          f"{_dist.get('indistinct', 0)}/未知 "
          f"{_dist.get('unknown', 0)}）、过溪 "
          + "、".join(f"{k} {v}" for k, v in sorted(_xing.items())))
    # access 受限禁行线（v6.39 §六）：现行口径（generalisation
    # build_road_records，只读核查）——access 本身不是符号，
    # restricted 标记（access ∈ {private, no} 或废弃）只令
    # legacy_level 落到 5（受限最低类），路段仍按地面实况
    # 符号绘制，图面无任何禁行表达（Lynn 水厂样本）。最小
    # 可行转化：从已有记录中筛 access ∈ {private, no} 且
    # restricted（legacy 级别 5）的段，交 draw_map 在道路
    # 层之上补画细紫禁行线，并在此日志计数。
    forbidden_roads = []
    try:
        for _rec, _meta, (_hw, _cs) in zip(
                road_records, org_meta["road_meta"], roads):
            if (_meta or {}).get("access") in ("private", "no") \
                    and _rec.get("restricted") \
                    and _rec.get("legacy_level") == 5 \
                    and len(_cs) >= 2:
                forbidden_roads.append(_cs)
        if forbidden_roads:
            _flen = sum(sum(math.dist(a, b)
                            for a, b in zip(_cs, _cs[1:]))
                        for _cs in forbidden_roads)
            print(f"  综合：access 受限段 {len(forbidden_roads)} 段"
                  f"（access=private/no 且受限最低类，合计 "
                  f"{_flen:.0f} m，只立项不落图，v6.49 改口径）")
        # v6.49：紫线不落图——access 标签与实地通行常有出
        # 入（QE 花园服务道标 no/private 却 foot=yes、步行
        # 可通，成图不画紫线；Lijian 圈注亦将其圈为多余
        # 线），且按「推断紫色须实勘」口径，受限段只进核
        # 勘清单、图面不 assert 禁行（推翻 v6.39 落图）。
        forbidden_roads = []
    except Exception as _e:
        forbidden_roads = []
        print(f"  综合：access 禁行线筛段跳过（{_e}）")

    # 岩石/峭壁候选（v6.20）：HRDEM DTM 坡度+曲率提取，只进
    # 核勘清单、不绘制为符号；非 HRDEM 区跳过并在清单注明。
    rock_cands, rock_note = [], None
    bank_cands, bank_lines = [], []
    # OSM 直标土坎（man_made=embankment）：测绘数据、非
    # DTM 推断，不受 v6.39 同进同出口径约束，按 ISOM 104
    # 棕色坎线落图（v6.49，QE 圈注对照——成图台地边缘的
    # 坎线有一部分正是 OSM 已标的 embankment，如喷泉花
    # 园西南台地边、停车场东南侧）。齿向按 OSM 线序（惯
    # 例左侧高侧、齿向右=下坡）；个别误向由核勘复核。
    for _el in elements:
        if _el.get("type") != "way":
            continue
        if (_el.get("tags") or {}).get("man_made") \
                != "embankment":
            continue
        _ecs = way_coords(_el, proj)
        if len(_ecs) >= 2:
            bank_lines.append(_ecs)
    if bank_lines:
        print(f"  综合：OSM 土坎落图 {len(bank_lines)} 条"
              "（man_made=embankment 直标，v6.49）")
    if _bench_bank_lines:
        # 台面坎唇（T 口径）：与 v6.39「DTM 土坎候选只立
        # 项」的区别——此批是建成系统内、经 Δh≥1 m 与长
        # 度门双重过滤的台地边（Lijian 2026-11-19 台面
        # 落图裁定＋生成在先口径），非全图原始梯度候选。
        bank_lines.extend(_bench_bank_lines)
        print(f"  综合：台面土坎落图 {len(_bench_bank_lines)}"
              " 段（Δh>1 m 唇段，T-3，待实勘核实）")
    if _bench_edge_lines:
        # 105.2 唇段入平台边线通道（等高线让行 T-10
        # 已覆盖此通道）：短距离定向不按尺寸忽略人
        # 工地貌（2026-11-20 定案）。
        platform_edges.extend(_bench_edge_lines)
        print(f"  综合：台面边线落图 {len(_bench_edge_lines)}"
              " 段（Δh 0.5–1 m 唇段，105.2 通道，"
              "待实勘核实）")
    if elev_source == "hrdem":
        try:
            _fine = _sample_fine_dtm(proj, half_w, half_h)
            if _fine is not None:
                rock_cands = _gen.extract_rock_candidates(*_fine)
                print(f"  综合：岩石/峭壁候选 {len(rock_cands)} 处"
                      "（DTM 推断，只进核勘清单、不绘制）")
                # 土坎候选（v6.36 S1 旧版曾「试绘」上图；
                # v6.39 §九地貌同进同出）：DTM 推断的低可信
                # 地貌与峭壁候选同口径——只进核勘清单、不试
                # 绘（Burnaby 23 坎拉出 1.5 km 齿线、成图无
                # 此物）。bank_lines 恒空，draw_map 的 banks
                # 通道保留兼容；候选仍经 bank_candidates 传
                # build_survey_items。
                bank_cands = _gen.extract_bank_candidates(*_fine)
                if bank_cands:
                    print(f"  综合：土坎候选 {len(bank_cands)} 处"
                          "（DTM 推断，只进核勘清单、不试绘，"
                          "v6.39 同进同出口径）")
            else:
                rock_note = ("HRDEM DTM 细网格采样失败，岩石/峭壁"
                             "候选提取跳过")
        except Exception as e:
            rock_note = f"岩石/峭壁候选提取失败跳过（{e}）"
            print(f"  综合：{rock_note}")
    else:
        rock_note = (f"本图高程为 {src_cn}（无 HRDEM DTM），岩石/"
                     "峭壁候选提取跳过——候选提取需要 LiDAR "
                     "地面模型")

    # 园艺地面优先（修复批 5c，2026-11-19）：花园/花坛是
    # 人工维护地面，地面本体由园艺类别自证——野生植被
    # 级（冠层记录、areas 植被面）不得压盖园面（QE 采
    # 石花园西瓣被 408 席子压园、撤销后透出公园黄实
    # 证；实勘亦判观赏床为分歧震中）。园内树由树点层
    # 表达。冠层记录与 areas 植被面按园艺面并集裁出，
    # canopy_draw 同步重建（公园让位在其后消费）。
    try:
        from shapely.ops import unary_union as _uu_orn
        _orn = [_p for _k, _p in areas
                if _k in ("garden", "flowerbed")]
        if _orn:
            _orn_u = _uu_orn(_orn)
            _orn_n = 0
            _new_recs = []
            for _r in canopy_records:
                if _r["poly"].intersects(_orn_u):
                    _parts = [q for q in
                              _gen._polygonal_parts(
                                  _r["poly"].difference(
                                      _orn_u))
                              if q.area >= 25.0]
                    _orn_n += 1
                    for _q in _parts:
                        _nr = dict(_r)
                        _nr["poly"] = _q
                        _new_recs.append(_nr)
                else:
                    _new_recs.append(_r)
            canopy_records = _new_recs
            canopy_draw = [(r["kind"], r["poly"])
                           for r in canopy_records]
            _na = []
            for _k, _p in areas:
                if _k in ("forest", "veg_slow",
                          "veg_walk", "veg_fight") \
                        and _p.intersects(_orn_u):
                    for _q in _gen._polygonal_parts(
                            _p.difference(_orn_u)):
                        if _q.area >= 25.0:
                            _na.append((_k, _q))
                else:
                    _na.append((_k, _p))
            areas = _na
            if _orn_n:
                print(f"  综合：园艺地面优先，冠层记录 "
                      f"{_orn_n} 面裁出花园/花坛"
                      "（修复批5c，园内不压野生级）")
    except Exception as _e:
        print(f"  综合：园艺地面优先跳过（{_e}）")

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
            # 不按 zip(areas, area_meta) 对齐：低带簇化等
            # 段重建 areas 后两者长度可不一致，zip 会把尾
            # 部追加的面（建成平面/绿岛）静默截断——v6.48/
            # v6.49 平面与绿岛实际未落图的真根（PROBE 二
            # 分定位，2026-11-18）。meta 仅在长度对齐时同
            # 步过滤，不对齐则原样保留（下游按长度守卫）。
            _aligned = len(org_meta["area_meta"]) == len(areas)
            _new_areas, _new_meta = [], []
            for _i, (_k, _p) in enumerate(areas):
                if _k == "park" and _cover_u is not None:
                    _p = _p.difference(_cover_u)
                elif _k == "marsh" and _water_u2 is not None:
                    _p = _p.difference(_water_u2)
                if _p is not None and not _p.is_empty:
                    _new_areas.append((_k, _p))
                    if _aligned:
                        _new_meta.append(
                            org_meta["area_meta"][_i])
            areas = _new_areas
            if _aligned:
                org_meta["area_meta"] = _new_meta
    except Exception as _e:
        print(f"  综合：公园让位处理跳过（{_e}）")

    # 市公共树清单（修复批 4，2026-11-19，Lijian「不能
    # 单靠 OSM」）：温哥华市开放数据的实测树位（坐标/
    # 树高/胸径）作散树主源，注入 points 与 OSM 树同走
    # 选画；冠层孤峰（下块）退为补充且与清单树 6 m 内
    # 去重（同一棵树以清单坐标为准）。清单不覆盖的地
    # 方自动空转回退，不依赖点云（无 LiDAR 帧同样可用）。
    _cov_tree_xy = []
    _cov_dia = {}
    try:
        if style == "sprint" and not _wild:
            import cov_data as _cov
            _ct = _cov.fetch_public_trees(proj, half_w,
                                          half_h)
            if _ct:
                _cov_tree_xy = [(_x, _y)
                                for _x, _y, _h, _d, _n in _ct]
                # 胸径查找（T-2 分隔带选画用：同簇优
                # 先留大径——单棵大树原则的数据抓手；
                # 清单坐标与注入点位同源同值，可按坐
                # 标元组直查）。
                _cov_dia = {(_x, _y): _d
                            for _x, _y, _h, _d, _n in _ct
                            if _d}
                points = list(points) + \
                    [(_x, _y, "tree")
                     for _x, _y in _cov_tree_xy]
                print(f"  综合：市公共树清单注入 "
                      f"{len(_cov_tree_xy)} 棵（修复批4，"
                      "实测树位主源）")
    except Exception as _e:
        print(f"  综合：市公共树清单跳过（{_e}）")

    # 冠层孤峰树点（临摹三轮，2026-11-19）：成图开阔地
    # 散树点密布（制图员逐棵标的参照树），我方此前只有
    # OSM natural=tree 节点、稀疏得多。点云 maxh3 的局
    # 部极大（15 m 窗、高 ≥5 m）即孤立树冠位置——按高
    # 度贪心、彼此 ≥10 m 注入 points 作 tree 候选，与
    # OSM 树同走下面的选画（林冠/水面/建筑内拦截、孤
    # 立留 417、成簇疏化降点）。仅公园短距离帧启用
    # （郊野帧冠层连片、孤峰无意义）。
    try:
        if style == "sprint" and not _wild \
                and _lb_grid is not None \
                and getattr(_lb_grid, "maxh3", None) is not None:
            from scipy import ndimage as _ndi_t
            _mh = _lb_grid.maxh3
            _dh = float(_lb_grid.d_half)
            _st = float(_lb_grid.d_step)
            _mx = _ndi_t.maximum_filter(_mh, size=5,
                                        mode="nearest")
            _pk = (_mh >= 5.0) & (_mh == _mx)
            _ii, _jj = np.where(_pk)
            _cands = []
            for _i, _j in zip(_ii, _jj):
                _e = -_dh + (int(_j) + 0.5) * _st
                _n = _dh - (int(_i) + 0.5) * _st
                _x, _y = _lb_grid.to_xy(_e, _n)
                if abs(_x) <= half_w and abs(_y) <= half_h:
                    _cands.append((float(_mh[_i, _j]), _x, _y))
            _cands.sort(reverse=True)
            _acc, _cells_t = [], {}
            # 清单树去重格（修复批 4）：孤峰与市清单树
            # 6 m 内视为同一棵，跳过（清单坐标更准）。
            _cov_cells = {}
            for _qx, _qy in _cov_tree_xy:
                _cov_cells.setdefault(
                    (int(_qx // 6), int(_qy // 6)),
                    []).append((_qx, _qy))
            for _h, _x, _y in _cands:
                if _cov_cells:
                    _cc = (int(_x // 6), int(_y // 6))
                    _dup = False
                    for _di in (-1, 0, 1):
                        for _dj in (-1, 0, 1):
                            for _qx, _qy in _cov_cells.get(
                                    (_cc[0] + _di,
                                     _cc[1] + _dj), ()):
                                if (_x - _qx) ** 2 \
                                        + (_y - _qy) ** 2 < 36:
                                    _dup = True
                                    break
                            if _dup:
                                break
                        if _dup:
                            break
                    if _dup:
                        continue
                _cell = (int(_x // 10), int(_y // 10))
                _hit = False
                for _di in (-1, 0, 1):
                    for _dj in (-1, 0, 1):
                        for _qx, _qy in _cells_t.get(
                                (_cell[0] + _di,
                                 _cell[1] + _dj), ()):
                            if (_x - _qx) ** 2 \
                                    + (_y - _qy) ** 2 < 100:
                                _hit = True
                                break
                        if _hit:
                            break
                    if _hit:
                        break
                if not _hit:
                    _acc.append((_x, _y))
                    _cells_t.setdefault(_cell,
                                        []).append((_x, _y))
            if _acc:
                points = list(points) + \
                    [(_x, _y, "tree") for _x, _y in _acc]
                print(f"  综合：冠层孤峰树点注入 "
                      f"{len(_acc)} 个候选（maxh3 局部极大"
                      " ≥5 m、间距 ≥10 m，临摹三轮）")
    except Exception as _e:
        print(f"  综合：冠层孤峰树点跳过（{_e}）")

    # 独立树选画（v6.28 追加，用户指认「绿圈别扭」）：ISOM
    # 417 是「突出大树」的选画符号——只给开阔地上显著的独
    # 立树。此前 OSM natural=tree 逐棵直译（Trout Lake
    # 724 棵全画、成排行道树与林内树一棵不落）。
    # v6.36 选画规则（参照价值判据，Lijian 2026-11-16）：
    # 旧规则把落在硬地/居民区底色上的树一律拦掉——UBC 红
    # 圈实测 33 棵校园树全灭（树站在铺装面上，而铺装面在
    # 拦截名单里）。新规则：① 只拦「地面自有表达」者——
    # 冠层分级面、OSM 林地/植被面、水面、花坛、建筑内的
    # 树不逐棵画；② 其余地面（开阔地、公园、校园、铺装、
    # 住宅区、无面归属地）上的树都是候选——它们是导航参
    # 照物；③ 候选中 20 m 内无同类的孤立树无条件保留，
    # 成簇者按 14 m 间距贪心（被疏者降为真位置树点，v6.40）。
    if points and any(k == "tree" for _x, _y, k in points):
        try:
            from shapely.ops import unary_union as _uu_tree
            from shapely.geometry import Point as _Pt
            _block_ps = [p for _k, p in canopy_draw]
            _block_ps += [p for _k, p in areas
                          if _k in ("forest", "veg_slow", "veg_walk",
                                    "veg_fight", "under_slow",
                                    "under_fight", "water",
                                    "flowerbed", "garden")]
            _block_ps += list(buildings)
            # 停车场口径（r90 忽略原则 → T-2 裁定，
            # Lijian 2026-11-20 11:37）：铺装面本体上
            # 的树是设施杂树、仍整场挡；分隔带（分车
            # 带）上的树放出拦截，按「单棵大树」原则
            # 少量保留——分隔带是成行列植的参照带，
            # 孤立/大径者读作独立参照物（与 v6.36
            # 「铺装地面树是参照物」合流，r91 全挡口
            # 径就此修订）。停车场面不再并入通用拦截
            # 集，单独判定：填洞版定场界、预扫内环面
            # （org_meta parking_dividers）定分隔带。
            _pk_polys = org_meta.get("parking_polys") or []
            _pk_solid_u = None
            _div_u = None
            if _pk_polys:
                _pk_solid_u = _uu_tree(
                    [Polygon(_pp.exterior)
                     for _pp in _pk_polys])
                _div_ps = org_meta.get(
                    "parking_dividers") or []
                if _div_ps:
                    _div_u = _uu_tree(_div_ps)
            _block_u = _uu_tree(_block_ps) if _block_ps else None
            _cand = []
            _div_cand = []
            for _x, _y, _k in points:
                if _k != "tree":
                    continue
                _pt = _Pt(_x, _y)
                if _block_u is not None and _block_u.contains(_pt):
                    continue
                if _pk_solid_u is not None \
                        and _pk_solid_u.contains(_pt):
                    if _div_u is not None \
                            and _div_u.contains(_pt):
                        _div_cand.append((_x, _y))
                    continue
                _cand.append((_x, _y))
            _iso_grid = {}
            for _tx, _ty in _cand:
                _iso_grid.setdefault(
                    (int(_tx // 20), int(_ty // 20)),
                    []).append((_tx, _ty))

            def _iso_tree(_tx, _ty):
                _c = (int(_tx // 20), int(_ty // 20))
                for _di in (-1, 0, 1):
                    for _dj in (-1, 0, 1):
                        for _qx, _qy in _iso_grid.get(
                                (_c[0] + _di, _c[1] + _dj), ()):
                            if (_qx, _qy) != (_tx, _ty) and \
                                    (_tx - _qx) ** 2 \
                                    + (_ty - _qy) ** 2 < 400:
                                return False
                return True

            _kept_xy, _cells = [], {}
            for _x, _y in _cand:
                if _iso_tree(_x, _y):
                    _kept_xy.append((_x, _y))
                    _cells.setdefault(
                        (int(_x // 14), int(_y // 14)),
                        []).append((_x, _y))
                    continue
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
            # 分隔带选画（T-2，单棵大树原则）：孤立
            # （20 m 内无其他分隔带候选）必留；成行
            # 列植按 24 m 间距贪心疏化（严于通常的
            # 14 m——带上只留少量），同簇优先大径
            # （市政清单胸径，无数据者按 0）；未选留
            # 者不画也不降点（带面本身已表达列植结
            # 构，再撒点即 r91 的满带树圈）。
            _div_kept = []
            if _div_cand:
                _div_cells = {}
                _div_sorted = sorted(
                    _div_cand,
                    key=lambda _xy: -(
                        _cov_dia.get(_xy) or 0))
                for _x, _y in _div_sorted:
                    _cell = (int(_x // 24), int(_y // 24))
                    _hit = False
                    for _di in (-1, 0, 1):
                        for _dj in (-1, 0, 1):
                            for _qx, _qy in _div_cells.get(
                                    (_cell[0] + _di,
                                     _cell[1] + _dj), ()):
                                if (_x - _qx) ** 2 \
                                        + (_y - _qy) ** 2 < 576:
                                    _hit = True
                                    break
                            if _hit:
                                break
                        if _hit:
                            break
                    if not _hit:
                        _div_kept.append((_x, _y))
                        _div_cells.setdefault(
                            _cell, []).append((_x, _y))
                _kept_xy += _div_kept
                print(f"  综合：停车场分隔带树 放出候选 "
                      f"{len(_div_cand)} 棵、按单棵大树原"
                      f"则选留 {len(_div_kept)} 棵（24 m "
                      f"疏化、大径优先，T-2 裁定）；未选"
                      f"留 {len(_div_cand) - len(_div_kept)} "
                      f"棵不画（带面已表达）")
            _kept_set = set(_kept_xy)
            _cand_set = set(_cand)
            _n_tree0 = sum(1 for _x, _y, _k in points if _k == "tree")
            # v6.40（撒点废止令）：被疏化掉的候选树不再消失，
            # 降为 tree_dot 真位置点（原位小圈/点）；organize
            # 阶段先行疏化产生的 tree_dot 一并在此过地面拦截
            # （落在冠层/水面/建筑内的不画，地面自有表达）。
            _new_pts, _n_dot = [], 0
            for _x, _y, _k in points:
                if _k == "tree":
                    if (_x, _y) in _kept_set:
                        _new_pts.append((_x, _y, _k))
                    elif (_x, _y) in _cand_set:
                        _new_pts.append((_x, _y, "tree_dot"))
                        _n_dot += 1
                elif _k == "tree_dot":
                    if _block_u is not None and _block_u.contains(
                            _Pt(_x, _y)):
                        continue
                    # 停车场内（含分隔带）不落树点：
                    # 本体是设施地面、分隔带未选留者
                    # 不降点（T-2）。
                    if _pk_solid_u is not None \
                            and _pk_solid_u.contains(
                                _Pt(_x, _y)):
                        continue
                    _new_pts.append((_x, _y, _k))
                    _n_dot += 1
                else:
                    _new_pts.append((_x, _y, _k))
            # 树点疏化（r90，忽略原则）：v6.40 的真位置
            # 树点此前全量落图——开阔地上每棵候选都是
            # 一个点，成图密度数倍于成图（SE 坡满图圈
            # 点、行列树成串实证）。制图员的点同样是选
            # 画：树点按 18 m 间距贪心疏化，成串行列只
            # 留疏点；417 圈（显著独立树）不动。
            _dot_cells, _fin_pts, _n_dot_drop = {}, [], 0
            for _x, _y, _k in _new_pts:
                if _k != "tree_dot":
                    _fin_pts.append((_x, _y, _k))
                    continue
                _cell = (int(_x // 18), int(_y // 18))
                _hit = False
                for _di in (-1, 0, 1):
                    for _dj in (-1, 0, 1):
                        for _qx, _qy in _dot_cells.get(
                                (_cell[0] + _di,
                                 _cell[1] + _dj), ()):
                            if (_x - _qx) ** 2 \
                                    + (_y - _qy) ** 2 < 324:
                                _hit = True
                                break
                        if _hit:
                            break
                    if _hit:
                        break
                if _hit:
                    _n_dot_drop += 1
                    continue
                _dot_cells.setdefault(_cell,
                                      []).append((_x, _y))
                _fin_pts.append((_x, _y, _k))
            points = _fin_pts
            print(f"  综合：独立树选画 {_n_tree0} → {len(_kept_xy)} 棵"
                  f"（417 显著独立树：孤立必留、成簇疏格、"
                  f"林冠/水面/建筑内不画）；真位置树点 "
                  f"{_n_dot - _n_dot_drop} 个（疏化成簇树原位"
                  f"表达，v6.40；r90 按忽略原则 18 m 再疏"
                  f"，撤 {_n_dot_drop} 个）")
        except Exception as _e:
            print(f"  综合：独立树选画跳过（{_e}）")

    # 等高线综合（v6.20）：保形平滑/抽稀（偏离上限钉死）、
    # 碎线抑制、陡坡区穿道路断开让位。失败回退旧绘制路径。
    contour_pack = None
    try:
        # v6.28：掩膜并集先净化（假海面曾让海岸图幅等高线全灭）
        _wu = _water_union_sanitised(areas, 4 * half_w * half_h)
        # 治理 G3：break_half_m 缺键曾让本工序静默停摆数轮
        # （KeyError 被外层 except 吞成普通回退）。先显式
        # 预检：缺键＝missing-dep 公告＋登记，与真失败分开。
        if _gov.sabotage_mode() == "drop_break_key" \
                and road_plans:
            road_plans[0].pop("break_half_m", None)
            print("  [治理自检] 已人为删除 road_plans[0] 的 "
                  "break_half_m 键（drop_break_key）")
        _miss_bh = [(_hw, _pl) for (_hw, _cs), _pl
                    in zip(roads, road_plans)
                    if "break_half_m" not in _pl]
        if _miss_bh:
            _gov.PROCS.set(
                "contour_generalisation", "missing-dep",
                f"{len(_miss_bh)} 条道路计划缺 break_half_m 键"
                f"（首例 {_miss_bh[0][0]}）——配置缺项，工序"
                f"无法运行（治理 G3）")
            print(f"  综合：⚠ 等高线综合配置缺项："
                  f"{len(_miss_bh)} 条道路计划缺 break_half_m "
                  f"键（首例 {_miss_bh[0][0]}）——此为配置缺席，"
                  f"不是「无等高线可综合」（治理 G3）")
        _break_lines = []
        for (_hw, _cs), _plan in zip(roads, road_plans):
            # 断线半宽由绘制计划给出口径（成带符号 = 路面
            # 半宽 + 边线余量；纸面符号线 ≈ 0.6 mm 总宽折
            # 算；v6.37 前按六级内联计算，口径不变）
            _break_lines.append((_cs, _plan["break_half_m"]))
        contour_pack = _gen.generalise_contours(
            elev, args.interval, scale, _break_lines, _wu,
            min_loop_area=180.0 if style == "sprint" else None)
        _cst = contour_pack["stats"]
        _gov.PROCS.set(
            "contour_generalisation", "changed",
            f"等高线 {_cst['lines_before']}→"
            f"{_cst['lines_after']} 条")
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
        # 等高线让坎线（T-10）：等高线不得与 105 类边线
        # 相触——在已落图的平台边线（105.2/501.1 通道）
        # 0.35 m 内切断等高线，坎线优先。104 土坎按规
        # 范只要求贴合协调、不在此切断。
        if platform_edges:
            try:
                from shapely.ops import unary_union as _cuu
                _edge_u = _cuu([LineString(_cs).buffer(0.35)
                                for _cs in platform_edges
                                if len(_cs) >= 2])

                def _cut(_coords):
                    _ln = LineString(_coords)
                    if not _ln.intersects(_edge_u):
                        return [_coords]
                    _df = _ln.difference(_edge_u)
                    _gs = []
                    if _df.geom_type == "LineString":
                        _gs = [_df]
                    elif hasattr(_df, "geoms"):
                        _gs = [_g for _g in _df.geoms
                               if _g.geom_type == "LineString"]
                    _out = []
                    for _g in _gs:
                        _cc = list(_g.coords)
                        if len(_cc) >= 2 and \
                                _g.length >= 4.0:
                            _out.append(_cc)
                    return _out

                _nl = []
                for _lv, _coords in contour_pack["lines"]:
                    for _cc in _cut(_coords):
                        _nl.append((_lv, _cc))
                contour_pack["lines"] = _nl
                if contour_pack.get("form_lines"):
                    _nf = []
                    for _coords in contour_pack["form_lines"]:
                        _nf.extend(_cut(_coords))
                    contour_pack["form_lines"] = _nf
                print(f"  综合：等高线在平台边线处切断"
                      f"（T-10，边线 {len(platform_edges)} 段）")
            except Exception as _ce:
                print(f"  综合：等高线切断跳过（{_ce}）")
    except Exception as e:
        contour_pack = None
        print(f"  综合：等高线综合失败、回退原始绘制（{e}）")
        if "contour_generalisation" not in _gov.PROCS.states:
            _gov.PROCS.set("contour_generalisation", "failed",
                           str(e))
        else:
            _gov.PROCS.set(
                "contour_generalisation",
                _gov.PROCS.states["contour_generalisation"]
                ["state"],
                _gov.PROCS.states["contour_generalisation"]
                ["detail"] + f"；随后回退原始绘制（{e}）")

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
    # OSM 要素快照（v6.36，用户队列）：每次生成把原始抓取
    # 结果存档，为「新旧数据差异 → 存疑项」（数据分新旧准
    # 则）打底——本版只落快照，差异比对逻辑下版。
    try:
        _snap = Path(f"{base}-osm.json")
        _snap.write_text(json.dumps(elements, ensure_ascii=False),
                         encoding="utf-8")
        print(f"  OSM 要素快照：{_snap}（{len(elements)} 个要素）")
    except Exception as _e:
        print(f"  OSM 要素快照保存失败（{_e}）")
    subtitle = (f"Orienteering map (auto-generated)  |  Scale 1:{scale}  |  "
                f"Contours {args.interval:g} m  |  {time.strftime('%Y-%m-%d')}"
                + (f"  |  {mode_label}" if mode_label else ""))
    # 市区建筑合并（v6.39 §八）：sprint 样式且框内建筑数
    # >400 时，相接/重叠的建筑面并成单一剪影。口径：直接
    # unary_union 后取连通分量——相接面自然并合，≥2 m 的
    # 真实间隙本就不相接、不会被并（间隙复核即此）。在此
    # 时点合并（路线已生成、近建筑语境与冠层掩膜已用完个
    # 体建筑），下游绘制/质检/导出见到的即图面剪影。forest
    # 样式不启用（林地逐栋口径是既定规则）。
    if style == "sprint" and len(buildings) > 400:
        try:
            _b_n0 = len(buildings)
            _bu = unary_union(buildings)
            _bcomps = list(_bu.geoms) if hasattr(_bu, "geoms") \
                else [_bu]
            _bcomps = [c for c in _bcomps
                       if c.geom_type in ("Polygon", "MultiPolygon")
                       and not c.is_empty]
            if 0 < len(_bcomps) < _b_n0:
                buildings = _bcomps
                print(f"  综合：市区建筑合并 {_b_n0} → "
                      f"{len(_bcomps)} 个剪影（相接/重叠足迹"
                      "并集，真实间隙保留，v6.39）")
        except Exception as _e:
            print(f"  综合：市区建筑合并跳过（{_e}）")
    # ---- v6.40 制图综合 + 先辨面后画路（短距离）----
    # ① 建筑综合扩展：间隙弥合合并（<0.3 mm 纸面间隙视为
    # 相接）+ 亚最小碎片省略计数；② 平台辨识：连续铺装面
    # （广场/平台/停车场 apron 连成片者）先成面，面内非干道
    # 线不再渲染为道路（Lijian 定规：先辨面、后画路；多级
    # 平台逐级成面、级间台阶 532 成带保留）；③ 点让位：次要
    # 点符号（树/树点）落入建筑/水面并集者省略计数，重要符
    # 号（地标/塔/泉/岩等）不动；④ 铺装碎面省略计数。全部
    # 省略均计数入日志，不许无声消失。
    if style == "sprint":
        try:
            _mm_g = scale / 1000.0

            def _frag_g(_p):
                _b = _p.bounds
                return min(_b[2] - _b[0], _b[3] - _b[1]) \
                    < 0.4 * _mm_g or _p.area < (0.4 * _mm_g) ** 2

            if len(buildings) > 400:
                _frag_in = sum(1 for _b in buildings if _frag_g(_b))
                _hg = 0.15 * _mm_g
                _closed = []
                for _b in buildings:
                    try:
                        _closed.append(_b.buffer(_hg))
                    except Exception:
                        _closed.append(_b)
                _cu = unary_union(_closed)
                _cc = list(_cu.geoms) if hasattr(_cu, "geoms") \
                    else [_cu]
                _kept_b, _omit_b = [], 0
                for _c in _cc:
                    try:
                        _c2 = _c.buffer(-_hg)
                    except Exception:
                        _c2 = _c
                    _ps = list(_c2.geoms) if hasattr(_c2, "geoms") \
                        else [_c2]
                    for _pp in _ps:
                        if _pp.is_empty or _pp.geom_type not in (
                                "Polygon", "MultiPolygon"):
                            continue
                        if _frag_g(_pp):
                            _omit_b += 1
                            continue
                        _kept_b.append(_pp)
                if _kept_b:
                    print(f"  综合：建筑间隙弥合（<0.3 mm 纸面间隙"
                          f"并合）{len(buildings)} → "
                          f"{len(_kept_b)} 个剪影；输入亚最小碎片 "
                          f"{_frag_in} 个、弥合后仍独立的亚最小碎片"
                          f"省略 {_omit_b} 个（计数入册，v6.40）")
                    buildings = _kept_b
            # ② 平台辨识与面内路抑制
            # 辨识口径（v6.40 两轮教训）：平台 = 真实铺装面以
            # ≤2 m 间隙闭合后的连通域，且：真实铺装占域面积
            # ≥80%、域内建筑覆盖 ≤15%、单片 ≤3 ha。禁用道路
            # 带做连接件——校园里 501 带会把全校铺装面连成巨
            # 型连通域、误吞整个路网（UBC 首跑实测 50.8 ha/
            # 抑制 2031 条）；占比门槛过低则城市街块（铺装面
            # 只占街块一部分、其余是建筑与绿化）整块被吞
            # （Downtown 二跑实测 57% 图幅/抑制 502 条）。
            # 广场/台地/停车场 apron 的面本身连片且几乎全
            # 铺装，闭合＋高占比即可成域；面内线是否抑制只
            # 看它是否落在域内。
            _paved0 = [p for k, p in areas if k == "paved"]
            if _paved0:
                _pu = unary_union(_paved0)
                try:
                    _bld_u2 = unary_union(buildings) if buildings \
                        else None
                except Exception:
                    _bld_u2 = None
                _all_u = _pu.buffer(2.0)
                _comps = list(_all_u.geoms) if hasattr(
                    _all_u, "geoms") else [_all_u]
                _plats = []
                for _c in _comps:
                    try:
                        _c2 = _c.buffer(-2.0)
                    except Exception:
                        continue
                    _ps = list(_c2.geoms) if hasattr(_c2, "geoms") \
                        else [_c2]
                    for _pp in _ps:
                        if _pp.is_empty or _pp.area < 400.0 \
                                or _pp.area > 30000.0:
                            continue
                        try:
                            _share = _pp.intersection(_pu).area \
                                / _pp.area
                            _bshare = 0.0
                            if _bld_u2 is not None:
                                _bshare = _pp.intersection(
                                    _bld_u2).area / _pp.area
                        except Exception:
                            _share, _bshare = 0.0, 1.0
                        if _share >= 0.8 and _bshare <= 0.15:
                            _plats.append(_pp)
                if _plats:
                    areas = areas + [("paved", _pp) for _pp in _plats]
                    org_meta["area_meta"] = org_meta["area_meta"] + [
                        {"evidence": "连续铺装面综合（v6.40 先辨面"
                                     "后画路：广场/平台/停车场连片）",
                         "confidence": "medium",
                         "key": "platform_face"} for _ in _plats]
                    _plat_u = unary_union(_plats)
                    _KEEP_HW = {"motorway", "trunk", "primary",
                                "secondary", "tertiary",
                                "residential", "unclassified",
                                "living_street"}
                    _sup_n, _sup_len = 0, 0.0
                    for (_hw2, _cs2), _pl2 in zip(roads, road_plans):
                        if _pl2["symbol"] == "532" \
                                or _hw2 in _KEEP_HW or len(_cs2) < 2:
                            continue
                        try:
                            _ln2 = LineString(_cs2)
                            _in = _ln2.intersection(_plat_u).length
                        except Exception:
                            continue
                        if _ln2.length > 0 and _in >= 0.85 * _ln2.length:
                            _pl2["pieces"] = []
                            _sup_n += 1
                            _sup_len += _in
                    print(f"  综合：连续铺装面辨识 {len(_plats)} 片"
                          f"（合计 {sum(p.area for p in _plats):.0f} "
                          f"m²）；面内非干道线抑制 {_sup_n} 条"
                          f"（面内段长 {_sup_len:.0f} m 不再成带，"
                          "台阶与干道保留，v6.40 先辨面后画路）")
            # ③ 点让位
            try:
                _solid = list(buildings) + [p for k, p in areas
                                            if k == "water"]
                _solid_u = unary_union(_solid) if _solid else None
            except Exception:
                _solid_u = None
            if _solid_u is not None and points:
                _kp, _yn = [], 0
                for _x, _y, _k in points:
                    if _k in ("tree", "tree_dot", "bench",
                              "picnic_table") and _solid_u.contains(
                            Point(_x, _y)):
                        _yn += 1
                        continue
                    _kp.append((_x, _y, _k))
                if _yn:
                    points = _kp
                    print(f"  综合：点让位 {_yn} 个（次要树点落入"
                          "建筑/水面并集，省略并计数；重要符号"
                          "不动，v6.40）")
            # ④ 铺装碎面省略
            if len(org_meta["area_meta"]) == len(areas):
                _ka, _km, _sl = [], [], 0
                for (_k, _p), _m in zip(areas,
                                        org_meta["area_meta"]):
                    if _k == "paved" and _frag_g(_p):
                        _sl += 1
                        continue
                    _ka.append((_k, _p))
                    _km.append(_m)
                if _sl:
                    areas, org_meta["area_meta"] = _ka, _km
                    print(f"  综合：铺装亚最小碎面省略 {_sl} 片"
                          "（计数入册，v6.40）")
        except Exception as _e:
            print(f"  综合：v6.40 综合段跳过（{_e}）")


    # 植被细化（v6.49，公园植被细化则，Lijian 2026-11-18
    # 18:00：「植被还是成片，只要有空就变成簇；这里不可能
    # 会有白色的植被」）：①路径切簇——步道走廊（两侧 2 m）
    # 是空隙，≥300 m² 的植被面被步道穿过时按走廊切开成
    # 簇、弃 <40 m² 碎屑，植被不许压路成片；②公园草坪默
    # 认——公园框（有 leisure=park 面）内，405 白面若
    # <1 ha 或贴建成区（铺装/建筑 5 m 内），改判 401 草
    # 坪黄：修剪型公园开阔地默认是草坪，白色须由大片连
    # 续真林地挣得（西坡野林大面保留 405）。areas 与
    # canopy_draw 同口径；核勘/裁决记录不动，只改图面。
    try:
        from shapely.ops import unary_union as _uu_v
        # 走廊半宽按图面画法分（临摹三轮，2026-11-19）：成带
        # 路（501/505 带）带宽 ~2.4 m，2.0 m 半宽合理；线符
        # 号路（505 线/506/507，纸面 0.34–0.35 mm ≈ 地面
        # 1.4 m）若也按 4 m 走廊切簇，细虚线会浮在一条白色
        # 宽沟中间（QE 花园西土路读成「拉链/铁路」，成图虚
        # 线小径直接压在植被上、只留发丝间隙）——线符号路
        # 半宽改 0.7 m（总宽 = 符号地面宽），植被仍不压线。
        def _corr_half(_plan):
            # r101 解耦：走廊半宽按 corridor_line（v6.53
            # 旧线绘谓词＝未铺装小径的物理 tread 口径），
            # 不再随显示符号（as_line）走——r101 步道升级
            # 把 362 段步道由带改线显示时，走廊曾随之变
            # 窄、切簇级联翻掉 q7/q9 探针面。显示归显示、
            # 切割归物理。
            if _plan is not None and (
                    _plan.get("corridor_line")
                    or _plan.get("symbol") in ("506", "507")):
                return 0.7
            return 2.0
        _path_u = _uu_v([LineString(_cs).buffer(_corr_half(_pl))
                         for (_h, _cs), _pl
                         in zip(roads, road_plans)
                         if _h in ("footway", "path", "cycleway")
                         and len(_cs) >= 2]) \
            if roads else None
        _veg_kinds = ("forest", "veg_slow", "veg_walk",
                      "veg_fight")

        def _split_veg(_lst):
            _out, _n = [], 0
            for _k, _p in _lst:
                if _path_u is not None and _k in _veg_kinds \
                        and _p.area >= 300.0 \
                        and _p.intersects(_path_u):
                    _parts = _gen._polygonal_parts(
                        _p.difference(_path_u))
                    if len(_parts) > 1:
                        _n += 1
                    for _q in _parts:
                        if _q.area >= 40.0:
                            _out.append((_k, _q))
                else:
                    _out.append((_k, _p))
            return _out, _n

        areas, _nv1 = _split_veg(areas)
        canopy_draw, _nv2 = _split_veg(canopy_draw)
        if _nv1 or _nv2:
            print(f"  综合：植被路径切簇 {_nv1 + _nv2} 面"
                  "（步道走廊为空隙，v6.49 细化则）")
        if any(_k == "park" for _k, _ in areas):
            _built_u = _uu_v(
                [_p.buffer(5.0) for _k, _p in areas
                 if _k == "paved"]
                + [_b.buffer(5.0) for _b in buildings])

            # 连片质量口径（综合判断，2026-11-19）：
            # 本则本意即「西坡野林大面保留 405」，但
            # 林面被路径切成 <1 ha 碎簇后逐面判、面
            # 面落空——按连通质量（3 m 缝合）判：
            # 质量 ≥1 ha 的林面不转草坪，碎簇属于
            # 整片林子、不是孤立草坪树丛。
            _lmass = {}
            try:
                _lf = [_p for _k, _p in areas
                       if _k == "forest"]
                _lf += [_p for _k, _p in canopy_draw
                        if _k == "forest"]
                if _lf:
                    _lu = _uu_v([_p.buffer(8.0)
                                 for _p in _lf])
                    _lcomps = _gen._polygonal_parts(_lu)
                    for _p in _lf:
                        _lmass[id(_p)] = max(
                            (sum(_q.area for _q in _lf
                                 if _q.intersects(_c))
                             for _c in _lcomps
                             if _p.intersects(_c)),
                            default=0.0)
            except Exception:
                _lmass = {}

            _grid_l = _lb_grid if "_lb_grid" in dir() \
                else None
            _body_l = _body_u if "_body_u" in dir() \
                else None

            def _lawn(_lst, _drop_discs=False):
                _out, _n = [], 0
                for _k, _p in _lst:
                    if _k == "forest" and (
                            _p.area < 10000.0
                            or _p.intersects(_built_u)) \
                            and _lmass.get(id(_p), 0.0) \
                            < 10000.0:
                        # 语义一致性（2026-11-19）：信
                        # 号已判植被（覆盖 ≥0.35，与地
                        # 面层降格同一道门）或落在林分
                        # 本体内的面，是已判林地——不
                        # 许在末道工序被尺寸口径改判草
                        # 坪。r48 实证：北缘带林面（信
                        # 号 0.93）与池南还原面均在此
                        # 被洗黄，判法自相矛盾。
                        _keep = False
                        try:
                            if _grid_l is not None and \
                                    _lbm.signal_coverage(
                                        _grid_l, _p,
                                        0.028) >= 0.35:
                                _keep = True
                            if not _keep and \
                                    _body_l is not None and \
                                    _p.intersection(
                                        _body_l).area \
                                    >= 0.5 * _p.area:
                                _keep = True
                        except Exception:
                            pass
                        if _keep:
                            _out.append((_k, _p))
                            continue
                        # 冠盘不转地面（r77，细节复
                        # 查）：圆盘形冠团面（填充率
                        # ≥0.88、150–900 m²）转判
                        # open 后是街边/草坪上的橙色
                        # 圆盘（SE 住宅区实测成排）；
                        # 冠边界非地面边界——areas 层
                        # 直接弃面，地面由底图自显
                        # （树以点符号另行表达）。
                        if _drop_discs:
                            try:
                                import math as _m_lw2
                                _bb = _p.bounds
                                _bw = _bb[2] - _bb[0]
                                _bh = _bb[3] - _bb[1]
                                if _bw > 0 and _bh > 0 \
                                        and 150.0 <= _p.area \
                                        <= 900.0 and \
                                        _p.area / (
                                            _m_lw2.pi / 4.0
                                            * _bw * _bh) \
                                        >= 0.88:
                                    _n += 1
                                    continue
                            except Exception:
                                pass
                        _out.append(("open", _p))
                        _n += 1
                    else:
                        _out.append((_k, _p))
                return _out, _n

            areas, _nl1 = _lawn(areas, _drop_discs=True)
            canopy_draw, _nl2 = _lawn(canopy_draw)
            if _nl1 or _nl2:
                print(f"  综合：公园草坪默认 {_nl1 + _nl2} 面"
                      "（405 白→401 草坪，v6.49 细化则）")
    except Exception as _e:
        print(f"  综合：植被细化跳过（{_e}）")

    # 林分本体内面纠正（综合判断，2026-11-19）：激光
    # 看得见地面的林分（信号覆盖 <0.35 且冠层有质
    # 地——及地空隙 ≥4% 或 maxh 起伏 std ≥10.5，
    # 区别于闭合林分的均质密封冠盖），整面单色判级
    # 是错的：地面实况是镶嵌，按低带场分带重画
    # （≤0.15→405、0.15–0.28→406、浓带保留原判
    # 级）。东坡树林实证（cov 0.187、std 11.7、空
    # 隙 7%，成图白底＋绿斑）；西坡闭合林分 cov
    # 0.11 的一面 std 8.6、空隙 2%——激光盲区，不
    # 在此列（伴生推定管辖）；cov 0.53 的一面由覆
    # 盖门直接排除。
    try:
        if not _wild and "_body_u" in dir() \
                and _body_u is not None \
                and "_lbv_field" in dir() \
                and "_lb_grid" in dir() \
                and _lb_grid is not None:
            import numpy as _np_fc
            from shapely.geometry import \
                box as _box_fc
            from shapely.geometry import \
                Point as _Pt_fc
            from shapely.ops import \
                unary_union as _uu_fc
            _fv, _fx0, _fy0, _fcs = _lbv_field

            def _band_u(_mask):
                _bs = []
                _iys, _ixs = _np_fc.nonzero(_mask)
                for _iy, _ix in zip(_iys, _ixs):
                    _bs.append(_box_fc(
                        _fx0 + _ix * _fcs,
                        _fy0 + _iy * _fcs,
                        _fx0 + (_ix + 1) * _fcs,
                        _fy0 + (_iy + 1) * _fcs))
                return _uu_fc(_bs) if _bs else None

            # 分带场改用「浓点占比」：band_c3 是重尾比
            # 值（双峰：≤0.15 或 ≫0.28），27 m 窗均值
            # 被浓尾拖高——树林实测 _fv 空场占比为 0，
            # 均值场分不出镶嵌。稳健场＝1 m 浓点
            # （band_c3 >0.28）在 27 m 窗内的占比，
            # 天然 [0,1]：≤0.10 地面基本空、0.10–
            # 0.30 灌木散布、>0.30 浓带。
            if "_share_sv" not in dir():
                from scipy import ndimage as _ndi_fc
                _bc3 = _lb_grid.band_c3
                _share1 = _ndi_fc.uniform_filter(
                    (_bc3 > 0.28).astype(float), size=27,
                    mode="nearest")
                _share_sv = _np_fc.full(_fv.shape, _np_fc.nan)
                for _iy in range(_fv.shape[0]):
                    for _ix in range(_fv.shape[1]):
                        _ccx = _fx0 + (_ix + 0.5) * _fcs
                        _ccy = _fy0 + (_iy + 0.5) * _fcs
                        _e, _n = _lb_grid.to_en(_ccx, _ccy)
                        _gi = int(_e + _lb_grid.g_half)
                        _gj = int(_lb_grid.g_half - _n)
                        if 0 <= _gj < _share1.shape[0] and \
                                0 <= _gi < _share1.shape[1]:
                            _share_sv[_iy, _ix] = float(
                                _share1[_gj, _gi])
            # 可见林分的分带（r58）：激光看得见地面
            # 时，制图员的默认是可跑——浓点占比
            # ≤0.30 一律先落 405，>0.30 才保留原判
            # 级作绿斑（东坡树林实测：0.10 阈值下
            # 绿仍占 49%，成图绿斑约两成）。
            _b405 = _band_u(_share_sv <= 0.30)
            _b406 = None
            # 公园地面分带（r67）：纠正域的空场里再
            # 分一层地面本性——细窗（15 m）冠层分数
            # <0.55 的是疏冠公园地（树间距开阔、地
            # 面是维护草皮），成图口径归 401 黄
            # （QE 树林成图实证：面内约六成是黄底
            # ＋散树点，白/绿只是林床斑块）；细窗
            # ≥0.55 的闭合林下空场才是 405 林床。
            # 27 m 密度场太糊分不开疏冠，必须细窗。
            # r70 撤销：细窗密度分带（r67）实测制
            # 造黄条——15 m 窗密度场在冠列之间呈列
            # 状噪声，分出的 park 段是 9 m 格元列，
            # 正是 Lijian 指的黄斑形态。本体内空场
            # 一律 405（r66 口径），树林基色配比残
            # 差另案（地面覆盖判读层）。
            _b401 = None
            # 锚定门（r63 二版）：纠正只动「锚在
            # OSM 林面上的面」——整面单色病只发生在
            # OSM 林面的写回席上（树林实证）；生成
            # 面（还原/缘边/崖下）各有自己的判级链，
            # 不归纠正管（r61 北带过冲的病根：生成
            # 的带面被纠正成白+绿镶嵌，而成图为草
            # 坪+树点、且 r60 未纠正时该带读数正
            # 好）。内核门（腐蚀纵深）首版实测把
            # 238 个候选杀到 6——栅格状本体腐蚀后
            # 普遍无内核，弃用。
            _mh3f = _lb_grid.maxh3
            _new_areas = []
            _n_fc = 0
            _corr_u_fc = []
            for _k, _p in areas:
                _done = False
                if _k in ("forest", "veg_slow",
                          "veg_walk", "veg_fight") \
                        and _p.area >= 400.0:
                    try:
                        _inb = _p.intersection(_body_u)
                        if _inb.area >= 0.5 * _p.area and \
                                ("_orig_veg_u" not in dir()
                                 or _orig_veg_u is None
                                 or _p.intersection(
                                     _orig_veg_u).area
                                 >= 0.5 * _p.area) and \
                                _lbm.signal_coverage(
                                    _lb_grid, _p,
                                    0.028) < 0.35:
                            _hv = []
                            _dv = []
                            for _x in _np_fc.arange(
                                    _p.bounds[0],
                                    _p.bounds[2], 3.0):
                                for _y in _np_fc.arange(
                                        _p.bounds[1],
                                        _p.bounds[3],
                                        3.0):
                                    if not _p.contains(
                                            _Pt_fc(
                                                float(_x),
                                                float(_y))):
                                        continue
                                    _e, _n = \
                                        _lb_grid.to_en(
                                            float(_x),
                                            float(_y))
                                    _ix_d = _d_idx(
                                        _e, _n, _mh3f)
                                    if _ix_d is not None:
                                        _dj, _di = _ix_d
                                        _mvv = float(
                                            _mh3f[_dj,
                                                  _di])
                                        if _mvv > -900.0:
                                            _hv.append(
                                                _mvv)
                                        if "_dens_veg" in \
                                                dir():
                                            _dv.append(
                                                float(
                                                    _dens_veg[
                                                        _dj,
                                                        _di]))
                            _hv = _np_fc.array(_hv)
                            _dmean = float(
                                _np_fc.mean(_dv)) \
                                if _dv else 1.0
                            # 本体内的场分带占比（浓点
                            # 占比场 _share_sv，≤0.10 为空场）
                            _cells_in = []
                            _ciys, _cixs = \
                                _np_fc.nonzero(
                                    _share_sv == _share_sv)
                            for _iy, _ix in zip(
                                    _ciys, _cixs):
                                _ccx = _fx0 + (
                                    _ix + 0.5) * _fcs
                                _ccy = _fy0 + (
                                    _iy + 0.5) * _fcs
                                if not (_p.bounds[0]
                                        <= _ccx
                                        <= _p.bounds[2]
                                        and _p.bounds[1]
                                        <= _ccy
                                        <= _p.bounds[3]):
                                    continue
                                if _inb.contains(
                                        _Pt_fc(_ccx,
                                               _ccy)):
                                    _cells_in.append(
                                        float(_share_sv[_iy,
                                                  _ix]))
                            _cells_in = _np_fc.array(
                                _cells_in)
                            _efrac = float(
                                (_cells_in <= 0.30)
                                .mean()) \
                                if len(_cells_in) else 0.0
                            print(
                                f"  纠正候选："
                                f"({_p.centroid.x:.0f},"
                                f"{_p.centroid.y:.0f}) "
                                f"{_k} {_p.area:.0f}m² "
                                f"dens {_dmean:.3f} "
                                f"空场 {_efrac:.2f} "
                                f"std "
                                f"{float(_hv.std()) if len(_hv) else 0:.1f} "
                                f"隙 "
                                f"{float((_hv < 2.0).mean()) if len(_hv) else 0:.2f}")
                            if len(_hv) > 20 and \
                                    _dmean <= 0.91 and \
                                    _efrac >= 0.50 and (
                                    float((_hv < 2.0)
                                          .mean()) >= 0.04
                                    or float(_hv.std())
                                    >= 10.5):
                                _keep = _inb
                                if _b405 is not None:
                                    _keep = _keep.difference(
                                        _b405)
                                if _b406 is not None:
                                    _keep = _keep.difference(
                                        _b406)
                                _segs = []
                                if _b405 is not None:
                                    _f405 = _inb \
                                        .intersection(_b405)
                                    if _b401 is not None:
                                        _segs.append((
                                            "park",
                                            _inb.intersection(
                                                _b401)))
                                        _f405 = _f405 \
                                            .difference(_b401)
                                    _segs.append((
                                        "forest", _f405))
                                if _b406 is not None:
                                    _segs.append((
                                        "veg_slow",
                                        _inb.intersection(
                                            _b406)))
                                _segs.append((_k, _keep))
                                _segs.append((
                                    _k,
                                    _p.difference(
                                        _body_u)))
                                _parts_fc = []
                                for _sk, _sg in _segs:
                                    for _q in _gen \
                                            ._polygonal_parts(
                                                _sg):
                                        if _q.area >= 120.0:
                                            _parts_fc.append(
                                                (_sk, _q))
                                if _parts_fc:
                                    for _sk, _q in \
                                            _parts_fc:
                                        _new_areas.append(
                                            (_sk, _q))
                                        org_meta[
                                            "area_meta"] \
                                            .append({
                                                "evidence":
                                                    "林分本体内"
                                                    "面纠正（激"
                                                    "光可见林分"
                                                    "场镶嵌）",
                                                "confidence":
                                                    "medium",
                                                "key":
                                                    "body_field"
                                                    "_correct"})
                                    _n_fc += 1
                                    _corr_u_fc.append(_p)
                                    _done = True
                    except Exception:
                        _done = False
                if not _done:
                    _new_areas.append((_k, _p))
            areas = _new_areas
            if _n_fc:
                print(f"  综合：林分本体内面纠正 {_n_fc} 面"
                      f"（激光可见林分整面单色改场镶嵌）")
            # 冠层记录对账（r62）：纠正过的林分内，冠
            # 层记录是按冠层密度判的级，会在白地板上
            # 再盖一层绿（r61 树林实测：植被区绿占
            # 38%，成图 21%）。记录 ≥50% 落在纠正域
            # 内且其质心浓点占比 ≤0.30 的，降为 405
            # 林地——与面纠正同一把尺。
            try:
                if _corr_u_fc and "_share_sv" in dir():
                    _cu = _uu_fc(_corr_u_fc)
                    _n_rec = 0
                    _new_cd = []
                    for _k, _p in canopy_draw:
                        if _k in ("veg_slow", "veg_walk",
                                  "veg_fight") \
                                and _p.intersection(
                                    _cu).area \
                                >= 0.5 * _p.area:
                            _ccx, _ccy = \
                                _p.centroid.x, \
                                _p.centroid.y
                            _iy = int(round(
                                (_fy0 - _ccy) / _fcs))
                            _ix = int(round(
                                (_ccx - _fx0) / _fcs))
                            if 0 <= _iy < _share_sv \
                                    .shape[0] \
                                    and 0 <= _ix \
                                    < _share_sv.shape[1]:
                                _shv = _share_sv[
                                    _iy, _ix]
                                if _shv == _shv \
                                        and _shv <= 0.30:
                                    _k = "forest"
                                    _n_rec += 1
                        _new_cd.append((_k, _p))
                    canopy_draw = _new_cd
                    if _n_rec:
                        print(f"  综合：冠层记录对账 "
                              f"{_n_rec} 条（纠正域内空"
                              f"场记录降 405）")
            except Exception as _re:
                print(f"  综合：冠层记录对账跳过（{_re}）")
    except Exception as _fe:
        print(f"  综合：林分本体内面纠正跳过（{_fe}）")

    # 林分本体终局垫底（综合判断，2026-11-19）：全部
    # 判级、切分、细化之后，林分本体仍未被任何判级
    # 面覆盖的地面不许透出公园黄底——林分内部的
    # 「底」是林地本身：闭合冠层（密度 ≥0.75）落
    # 406 伴生推定，其余落 405。r49 画时面清单实
    # 证：验收点上正确的面都在，失分全在碎面缝隙
    # 透黄。路径只留已切的线宽走廊。
    try:
        if not _wild and "_body_u" in dir() \
                and _body_u is not None:
            from shapely.ops import unary_union as _uu_ul
            _cov_ul = [_p for _k, _p in areas
                       if _k in ("forest", "veg_slow",
                                 "veg_walk", "veg_fight",
                                 "under_slow", "under_fight",
                                 "water", "paved", "roof",
                                 "garden", "flowerbed",
                                 "island", "construction")]
            # 注意：冠层记录不算覆盖——记录画在底面之
            # 下，被 park/open 盖住的记录等于不存在
            # （r51 q6 实证：记录在、图面黄）。本体地
            # 面若被记录覆盖 ≥50%，垫底继承记录判级；
            # 其余按密度落默认级。
            _cov_ul += list(buildings)
            _rem_ul = _body_u
            if _cov_ul:
                _rem_ul = _rem_ul.difference(
                    _uu_ul(_cov_ul))
            if "_demoted_u" in dir() \
                    and _demoted_u is not None:
                _rem_ul = _rem_ul.difference(_demoted_u)
            if "_path_u" in dir() \
                    and _path_u is not None:
                _rem_ul = _rem_ul.difference(_path_u)
            # 白地板（2026-11-19 晚，Lijian 指黄斑）：
            # 先给本体铺一层 405——本体减硬面/建筑/
            # 降格裁决/路廊，不减植被面（地板在一切
            # 植被面之下，areas 按面积降序绘制、大面
            # 先画垫底）。自此林分内任何缝隙透白不
            # 透黄，与成图「白底＋绿斑」模型一致。
            _floor_ok = False
            try:
                _fl = _body_u
                # 地板域扩展（r68，黄斑复查）：地板只
                # 铺本体时，植被面收缩咬口与面间缝若
                # 落在本体外，底下仍透黄——地板域改
                # 为 本体 ∪ 现存全部植被面（地板在植
                # 被面之下不可见，只补缝与咬口）。
                _veg_now = [_p for _k, _p in areas
                            if _k in ("forest", "veg_slow",
                                      "veg_walk", "veg_fight",
                                      "under_slow",
                                      "under_fight")]
                if _veg_now:
                    _fl = _fl.union(_uu_ul(_veg_now))
                # 原始林面并入地板域（r69）：收缩/回
                # 切的咬口按定义落在「原始面内、现面
                # 外」——现面并集盖不住咬口，须用低带
                # 工序前的原始 OSM 林面并集（咬口在
                # 其内、地板垫其下只补缝不改判级）。
                if "_orig_veg_u" in dir() \
                        and _orig_veg_u is not None:
                    _fl = _fl.union(_orig_veg_u)
                _hard = [_p for _k, _p in areas
                         if _k in ("water", "paved",
                                   "roof", "garden",
                                   "flowerbed", "island",
                                   "construction")]
                _hard += list(buildings)
                if _hard:
                    _fl = _fl.difference(_uu_ul(_hard))
                if "_demoted_u" in dir() \
                        and _demoted_u is not None:
                    _fl = _fl.difference(_demoted_u)
                # 地板域不作任何膨胀（r76 撤回
                # r72/r73 的闭合＋填孔）：整域 +16/−7
                # 会跨过林间草坪搭桥、填孔把草坪口
                # 袋整口吞掉，地板一度漫过草坪
                # （120,709 m² 巨面）——只是绘制两
                # 趟制下地板在下层看不见，r74 底面
                # 再差分把它曝光。斑间缝隙改由底面
                # 再差分处的覆盖闭合处理（只扣底
                # 面、不生新面，缝里露图面白）。
                if "_path_u" in dir() \
                        and _path_u is not None:
                    _fl = _fl.difference(_path_u)
                _n_fl = 0
                for _q in _gen._polygonal_parts(_fl):
                    # 【T-1 登记，2026-11-20】<120 跳
                    # 过是垫底工序门（缝隙级残面不单
                    # 独成地板面、由底面再差分兜底），
                    # 不是图面最小面积规则（分层表见
                    # CARTOGRAPHY-CHECKLIST「最小面积
                    # 分表（T-1）」），维持待议。
                    if _q.area < 120.0:
                        continue
                    areas.append(("forest", _q))
                    org_meta["area_meta"].append({
                        "evidence": "林分本体白地板"
                                    "（缝隙透白不透黄）",
                        "confidence": "medium",
                        "key": "stand_floor"})
                    _n_fl += 1
                _floor_ok = _n_fl > 0
                if _n_fl:
                    print(f"  综合：林分本体白地板 "
                          f"{_n_fl} 面（405 垫底）")
            except Exception as _fle:
                print(f"  综合：白地板跳过（{_fle}）")
            _n_ul = 0
            for _q in _gen._polygonal_parts(_rem_ul):
                if _q.area < 120.0:
                    continue
                _kind_ul = None
                _best_ov = 0.5 * _q.area
                for _rk, _rp in canopy_draw:
                    if _rk not in ("forest", "veg_slow",
                                   "veg_walk", "veg_fight",
                                   "under_slow",
                                   "under_fight"):
                        continue
                    if not _rp.intersects(_q):
                        continue
                    _ov = _rp.intersection(_q).area
                    if _ov > _best_ov:
                        _best_ov = _ov
                        _kind_ul = _rk
                if _kind_ul is None:
                    # 无记录继承时按地面浓点占比判级
                    # （旧口径按冠层密度 ≥0.75 落 406
                    # 把空地草坪带整片涂浅绿——黄斑特
                    # 写的元凶之一，已废）：占比 ≤0.10
                    # 地面空 → 405（有白地板时与地板
                    # 同色、免叠）；0.10–0.30 → 406；
                    # >0.30 → 408。
                    _kind_ul = "forest"
                    if "_share_sv" in dir():
                        _ce = _q.centroid
                        _cix = int((_ce.x - _fx0) / _fcs)
                        _ciy = int((_ce.y - _fy0) / _fcs)
                        if 0 <= _ciy < _share_sv.shape[0] and \
                                0 <= _cix < _share_sv.shape[1]:
                            _shv = float(_share_sv[_ciy, _cix])
                            if _shv == _shv:
                                if _shv > 0.30:
                                    _kind_ul = "veg_walk"
                                elif _shv > 0.10:
                                    _kind_ul = "veg_slow"
                                elif "_dens_veg" in dir() \
                                        and _dens_veg \
                                        is not None:
                                    # 闭合冠层守卫（审
                                    # 计 M-2）：浓点占比
                                    # 有读数且读空、而面
                                    # 内冠层密度均值
                                    # ≥0.75——闭合冠层下
                                    # 激光看不见林床，
                                    # 「空」低可信（实勘
                                    # 定案），伴生推定
                                    # 406。与 P-6 已废规
                                    # 则的区别：那条是无
                                    # 地面读数时凭冠层密
                                    # 度单独升 406；此守
                                    # 卫只在地面读空＋冠
                                    # 层闭合两证并发时
                                    # 拦截 405。
                                    _dm_ul = _grid_mean(
                                        _dens_veg, _q)
                                    if _dm_ul is not None \
                                            and _dm_ul >= 0.75:
                                        _kind_ul = "veg_slow"
                    # 旧 fallback 已删（审计 P-6，2026-11-
                    # 20）：「冠层密度 ≥0.75→406」是已明文
                    # 废除的规则（黄斑元凶），不得以兜底形
                    # 式残留——浓点占比缺失时保持 forest，
                    # 不许冠层密度单独升 406。
                if _kind_ul == "forest" and _floor_ok:
                    continue
                areas.append((_kind_ul, _q))
                org_meta["area_meta"].append({
                    "evidence": "林分本体终局垫底"
                                "（缝隙不透黄，综合判断）",
                    "confidence": "medium",
                    "key": "stand_underlay"})
                _n_ul += 1
            if _n_ul:
                print(f"  综合：林分本体终局垫底 {_n_ul} 面"
                      f"（判级缝隙按本体落级）")
    except Exception as _ue:
        print(f"  综合：林分本体终局垫底跳过（{_ue}）")

    # 植被面自然化平滑（2026-11-19 Lijian 定案：植被
    # 边界不要锐角、不要小矩形台阶，要平滑过渡）：
    # 全部面工序完成后，对栅格来源的植被面（补白/
    # 还原/垫底/升面/场重判——皆由格元拼成，直角顶
    # 点占比高）做分档抽稀＋Chaikin 圆角；矢量面不
    # 碰。放在垫底之后、绘图之前，是几何的最后一道。
    # 建成区植被面门（r90 自查）：郊区住宅块里，冠
    # 层/低带信号在私家花园上空成条成片（后院树冠
    # 列），fringe/还原工序把它们做成 forest/veg
    # 面——图上每块宅地都是绿条纹。判据是建成语
    # 境：面质心 30 m 内有 ≥3 栋建筑的小型绿面
    # （<2,500 m²）是花园树冠、不是林地——撤除（地
    # 面回归住宅底色口径；住宅填充逻辑冻结、不
    # 动）。公园内的面四周无建筑群，不受影响。
    try:
        if not _wild and buildings:
            _bgrid = {}
            for _bp2 in buildings:
                _bc2 = _bp2.centroid
                _bgrid.setdefault(
                    (int(_bc2.x // 30), int(_bc2.y // 30)),
                    []).append((_bc2.x, _bc2.y))

            def _nb_bld(_x, _y):
                _c = (int(_x // 30), int(_y // 30))
                _n = 0
                for _di in (-1, 0, 1):
                    for _dj in (-1, 0, 1):
                        for _qx, _qy in _bgrid.get(
                                (_c[0] + _di, _c[1] + _dj),
                                ()):
                            if (_x - _qx) ** 2 \
                                    + (_y - _qy) ** 2 <= 900:
                                _n += 1
                return _n

            _na_bg, _n_bg = [], 0
            for _k, _p in areas:
                if _k in ("forest", "veg_slow", "veg_walk",
                          "veg_fight") \
                        and _p.area < 2500.0:
                    _pc = _p.centroid
                    if _nb_bld(_pc.x, _pc.y) >= 3:
                        _n_bg += 1
                        continue
                _na_bg.append((_k, _p))
            areas = _na_bg
            if _n_bg:
                print(f"  综合：建成区植被面门撤除 {_n_bg} "
                      f"面（住宅块花园树冠条，r90 自查）")
    except Exception as _bge:
        print(f"  综合：建成区植被面门跳过（{_bge}）")
    # 大面拆簇（r78，蓝圈裁决「要成簇不要成片」；
    # r82 门槛 3,000→1,500 m²——蓝圈坡面是多面镶
    # 嵌、单面多在 3,000 以下，首版只命中 2 面）：
    # 公园语境下 ≥1,500 m² 的整片绿面按浓点占比场
    # 的内部鞍部拆开：场值低于鞍线（410 面 ≤0.22、
    # 408 面 ≤0.10、406 面 ≤0.05）的部分降一级，
    # 高场部分保持原级成簇——整片变「高簇＋低一级
    # 基质」，与成图的镶嵌读法一致；高场部分不足
    # 四成则不拆（场不支持）。路廊 410 长条面多在
    # 3,000 m² 以下、天然豁免（路墙成带是裁决口径）。
    try:
        _r112_stage_dump("pre_split", areas, canopy_draw)
        _gov.TRACE.snapshot("pre_split", areas, canopy_draw)
        if "_share_sv" in dir() and _share_sv is not None \
                and not _wild:
            if "_fx0" not in dir() and "_lbv_field" in dir():
                _fv2, _fx0, _fy0, _fcs = _lbv_field
            from shapely.ops import unary_union as _uu_sb
            from shapely.geometry import box

            def _field_poly_sb(_thr):
                _msk = (_share_sv > _thr)
                _cells = []
                _jj, _ii = np.where(_msk)
                for _j, _i in zip(_jj, _ii):
                    _x0 = _fx0 + _i * _fcs
                    _y0 = _fy0 + _j * _fcs
                    _cells.append(box(_x0, _y0,
                                      _x0 + _fcs, _y0 + _fcs))
                if not _cells:
                    return None
                return _uu_sb(_cells)

            _saddle = {"veg_fight": (0.22, "veg_walk"),
                       "veg_walk": (0.10, "veg_slow"),
                       "veg_slow": (0.12, "forest")}
            _fp_cache = {}
            # 景观地面拆分（r84，北带根治二版）：
            # 大绿面（≥1,500 m²）内浓点占比 ≤0.12
            # 的连片低区（≥1,000 m²），若其边缘邻
            # 接非植被地面（草坪/铺装/水面/花园）
            # ≥45%，是景观块边缘的植树草坪 → 降
            # park；被林体包围的低区是林床空地
            # （405 本色），不动。早期降格阶段的
            # 面已被收缩/分斑切碎、判据够不着整
            # 席——整席在此按最终几何判。
            try:
                _nv = [_p for _k, _p in areas
                       if _k in ("park", "open", "paved",
                                 "water", "roof", "garden",
                                 "pitch_grass")]
                _nv_u = _uu_sb(_nv) if _nv else None
                _hi12 = _field_poly_sb(0.12)
                if _nv_u is not None \
                        and _hi12 is not None:
                    _na_ls, _n_ls = [], 0
                    for _k, _p in areas:
                        if _k not in ("forest", "veg_slow",
                                      "veg_walk",
                                      "veg_fight") \
                                or _p.area < 1500.0:
                            _na_ls.append((_k, _p))
                            continue
                        _lo = _p.difference(_hi12)
                        _dem = []
                        for _q in _gen._polygonal_parts(_lo):
                            if _q.area < 1000.0:
                                continue
                            _ring = _q.buffer(6.0) \
                                .difference(_q)
                            if _ring.area <= 0:
                                continue
                            _adj = _ring.intersection(
                                _nv_u).area / _ring.area
                            if _adj >= 0.45:
                                _dem.append(_q)
                        if not _dem:
                            _na_ls.append((_k, _p))
                            continue
                        _dem_u = _uu_sb(_dem)
                        _rest = _p.difference(_dem_u)
                        # 齿列清除（r86 实测二版）：高场
                        # 区向低区伸出的 1 格宽齿列是整
                        # 体的一部分、逐件细条守卫够不
                        # 着——对高场余部做开运算（内缩
                        # /外扩 4.5 m），齿列并入降格
                        # 侧；齿量 >余部 25% 时说明高场
                        # 本身就是窄结构，不强拆。
                        try:
                            _open = _rest.buffer(-4.5) \
                                .buffer(4.5)
                            _teeth = _rest.difference(
                                _open)
                            if 0 < _teeth.area \
                                    <= 0.25 * _rest.area:
                                _dem.extend(
                                    _gen._polygonal_parts(
                                        _teeth))
                                _rest = _open
                        except Exception:
                            pass
                        # 孔洞回填（r88 定因）：降格面
                        # 里被高场孤岛穿出的孔，孤岛若
                        # 被后续碎条清除撤走就露白纸
                        # （北带黄区白缝实测）——降格
                        # 面按外环回填、高场余部同步
                        # 扣除回填区（孤岛并入草坪）；
                        # 孔内的水面/屋面等硬地物按面
                        # 积序后画叠上，不受影响。
                        try:
                            from shapely.geometry import \
                                Polygon as _Poly_ls
                            _filled = []
                            for _q in _dem:
                                for _r in _gen \
                                        ._polygonal_parts(
                                            _q):
                                    _filled.append(
                                        _Poly_ls(
                                            _r.exterior))
                            if _filled:
                                _dem_f = _uu_sb(_filled)
                                _rest = _rest.difference(
                                    _dem_f)
                                _dem = _gen \
                                    ._polygonal_parts(
                                        _dem_f)
                        except Exception:
                            pass
                        for _q in _gen._polygonal_parts(
                                _rest):
                            if _q.area >= 120.0:
                                # 细条守卫：拆分后留下的
                                # 1–2 格宽高场细条（<400
                                # m²、短边 ≤14 m、长宽比
                                # ≥1.8）是格网列纹、不是
                                # 林簇——并入降格侧，免
                                # 黄底上浮白条（r85–r87
                                # 实测：条宽 9–13 m，内
                                # 缩法够不着，改用包围盒
                                # 条形判据；浑圆小簇长宽
                                # 比 <1.8 不受影响）。
                                _qb = _q.bounds
                                _qw = _qb[2] - _qb[0]
                                _qh = _qb[3] - _qb[1]
                                _strip = (
                                    _q.area < 400.0
                                    and min(_qw, _qh) <= 14.0
                                    and max(_qw, _qh)
                                    >= 1.8 * max(
                                        min(_qw, _qh), 0.1))
                                if _strip:
                                    _na_ls.append(
                                        ("park", _q))
                                else:
                                    _na_ls.append((_k, _q))
                        for _q in _dem:
                            _na_ls.append(("park", _q))
                        _n_ls += 1
                    areas = _na_ls
                    if _n_ls:
                        print(f"  综合：景观地面拆分 "
                              f"{_n_ls} 面（大绿面低信号"
                              f"边缘区降草坪，r84）")
            except Exception as _lse:
                print(f"  综合：景观地面拆分跳过"
                      f"（{_lse}）")
            _na_sb, _n_sb = [], 0
            for _k, _p in areas:
                if _k not in _saddle or _p.area < 900.0:
                    _na_sb.append((_k, _p))
                    continue
                _thr, _down = _saddle[_k]
                if _thr not in _fp_cache:
                    _fp_cache[_thr] = _field_poly_sb(_thr)
                _fp = _fp_cache[_thr]
                if _fp is None:
                    _na_sb.append((_k, _p))
                    continue
                _hi = _p.intersection(_fp)
                if _hi.area < 0.40 * _p.area:
                    _na_sb.append((_k, _p))
                    continue
                _lo = _p.difference(_fp)
                _did = False
                for _q in _gen._polygonal_parts(_hi):
                    if _q.area >= 120.0:
                        _na_sb.append((_k, _q))
                        _did = True
                for _q in _gen._polygonal_parts(_lo):
                    if _q.area >= 120.0:
                        # 成簇口径（r90 自查，Lijian
                        # 2026-11-20「绿地还是一片，要成
                        # 簇」）：低场大块（≥400 m²）不
                        # 再降一级留绿——那只是把整片换
                        # 个浅绿，仍是一片；直接回林床
                        # （405），绿只留在场值高的簇
                        # 上，簇间见白才成镶嵌。小块
                        # （120–400）维持降一级。
                        _lo_kind = "forest" if (
                            _q.area >= 400.0
                            and _k in ("veg_walk",
                                       "veg_slow")) else _down
                        _na_sb.append((_lo_kind, _q))
                        _did = True
                if _did:
                    _n_sb += 1
                else:
                    _na_sb.append((_k, _p))
            areas = _na_sb
            if _n_sb:
                print(f"  综合：大面拆簇 {_n_sb} 面"
                      f"（≥1,500 m² 整片绿按场鞍部降级"
                      f"成簇，r78 蓝圈裁决）")
    except Exception as _sbe:
        print(f"  综合：大面拆簇跳过（{_sbe}）")
    # 实勘裁决点覆盖（r78，L4 口径）：Lijian 圈注
    # 裁决的点位（圆心＋半径）内，植被面一律按裁决
    # 级别落图——实勘裁决是判级链的最终层（v1.6
    # L4），压过一切场判读。本批两点均为 410 不可
    # 通过：花园东缘挡墙下条带（红圈 2）、花园西坡
    # 小圈（紫圈）。后续圈注裁决续加此表。
    try:
        _verdicts = [
            (-99.0, 24.0, 20.0, "veg_fight",
             "花园东缘墙下带（2026-11-19 圈注）"),
            (-258.0, -65.0, 18.0, "veg_fight",
             "花园西坡小圈（2026-11-19 圈注）"),
        ]
        from shapely.geometry import Point as _Pt_vd
        _n_vd = 0
        _na_vd = []
        for _k, _p in areas:
            if _k not in ("forest", "veg_slow", "veg_walk",
                          "veg_fight"):
                _na_vd.append((_k, _p))
                continue
            _rest = _p
            _hit_any = False
            for _vx, _vy, _vr, _vk, _vn in _verdicts:
                if _k == _vk:
                    continue
                _disc = _Pt_vd(_vx, _vy).buffer(_vr)
                if not _rest.intersects(_disc):
                    continue
                _in = _rest.intersection(_disc)
                for _q in _gen._polygonal_parts(_in):
                    if _q.area >= 30.0:
                        _na_vd.append((_vk, _q))
                        _hit_any = True
                _rest = _rest.difference(_disc)
            if _hit_any:
                _n_vd += 1
                for _q in _gen._polygonal_parts(_rest):
                    if _q.area >= 30.0:
                        _na_vd.append((_k, _q))
            else:
                _na_vd.append((_k, _p))
        areas = _na_vd
        if _n_vd:
            print(f"  综合：实勘裁决点覆盖 {_n_vd} 面"
                  f"（L4 裁决压过场判读，r78）")
    except Exception as _vde:
        print(f"  综合：裁决点覆盖跳过（{_vde}）")
    _r112_stage_dump("post_verdict", areas, canopy_draw)
    _gov.TRACE.snapshot("post_verdict", areas, canopy_draw)
    # 铺装面植被碎片清除（r92，Lijian「山顶广场太
    # 乱」）：大铺装平面（≥2,500 m²）上的小植被面
    # （<600 m² 且 ≥70% 压在铺装上）是 fringe/升面
    # 工序蹭上广场的绿碎片——铺装地面上的种植由
    # 岛层（花坛）表达，绿碎片与花坛岛双重表达只
    # 剩乱。压盖 <70% 者是坡面植被探进平面边缘，
    # 留；≥600 m² 的整块（真台地种植）留。
    try:
        from shapely.ops import unary_union as _uu_pv
        _big_paved = [_p for _k, _p in areas
                      if _k == "paved"
                      and _p.area >= 2500.0]
        if _big_paved:
            _bp_u = _uu_pv(_big_paved)
            _na_pv, _n_pv = [], 0
            for _k, _p in areas:
                if _k in ("forest", "veg_slow", "veg_walk",
                          "veg_fight", "under_slow",
                          "under_fight") \
                        and _p.area < 600.0 \
                        and not _gen.median_shape(_p):
                    # 隔离带形豁免：长条种植带是人工
                    # 地物表达、不按尺寸忽略（2026-
                    # 11-20 定案）。
                    if _p.intersection(_bp_u).area \
                            >= 0.7 * _p.area:
                        _n_pv += 1
                        continue
                _na_pv.append((_k, _p))
            areas = _na_pv
            if _n_pv:
                print(f"  综合：铺装面植被碎片清除 {_n_pv} "
                      f"面（大平面绿碎片归岛层表达，r92）")
    except Exception as _pve:
        print(f"  综合：铺装面植被碎片清除跳过（{_pve}）")
    # 底面再差分（r74 定因，黄斑总根）：绘制分两
    # 趟——forest/campus 在下层（zorder 0.4），park/
    # open 等底面在上层（zorder 1）。organize 的优
    # 先级差分只扣组织时的面；此后各工序新建的林
    # 面（地板/还原/林缘重判/纠正段）全在下层，会
    # 被公园底面整张盖黄——图上只剩上层绿斑离散
    # 浮在黄底上、斑间透黄成梳齿条（水库西坡实
    # 证，r71 探针 strip2 点栈底只有 park 面）。
    # 绘图前把 park/open 底面按最终植被覆盖（林
    # 面＋冠层记录）重新差分一遍：底面只在没有植
    # 被面覆盖处出图，与成图「白底＋绿斑、黄只在
    # 真草坪」的模型一致。
    try:
        from shapely.ops import unary_union as _uu_bd
        # 覆盖只认 areas 植被面（r75 修正）：冠层
        # 记录是树冠——草坪上的树冠地面仍是草坪，
        # 制图员画黄底＋树点；r74 把记录并入覆盖
        # 后，草坪被树冠打洞成白斑（西窗黄
        # 21.2→2.6、北带黄 29.9→1.3，与成图正
        # 反）。真林地记录早已经升面工序进
        # areas，记录层只剩冠层表达，不参与扣减。
        _cov_all = [_p for _k, _p in areas
                    if _k in ("forest", "veg_slow",
                              "veg_walk", "veg_fight",
                              "under_slow", "under_fight")]
        if _cov_all:
            # 覆盖先作 ±9 m 对称闭合再扣底面：植
            # 被斑块之间的 1–2 格元斑点缝（≤18 m）
            # 一并扣掉，缝里露图面白＝林地地面；
            # 对称闭合不净扩，林缘不外漫。
            _cov_u = _uu_bd(_cov_all)
            _cov_u = _cov_u.buffer(9.0).buffer(-9.0)
            _rediff_cov103 = _cov_u
            _na2 = []
            _n_bd = 0
            for _k, _p in areas:
                if _k in ("park", "open"):
                    _q = _p.difference(_cov_u)
                    _n_bd += 1
                    for _r in _gen._polygonal_parts(_q):
                        if _r.area >= 25.0:
                            _na2.append((_k, _r))
                    continue
                _na2.append((_k, _p))
            areas = _na2
            if _n_bd:
                print(f"  综合：底面再差分 {_n_bd} 面"
                      f"（按最终植被覆盖扣减，下层林面"
                      f"不再被底面盖黄）")
    except Exception as _bde:
        print(f"  综合：底面再差分跳过（{_bde}）")


    # 栅格碎条清除（r68，黄斑复查同批）：1 格宽的
    # 栅格碎条（均宽 <6.5 m、面积 <600 m²、直角顶
    # 点占比 ≥0.30）平滑救不回来（抽稀校验必拒），
    # 留在图上就是条形码碎纹——整条撤除，底下地板
    # （405）或底面接管。矢量面（直角占比低）不碰；
    # 成图口径：这种碎条不是绿篱/骑行线那类有长度
    # 的线状地物，只是格元碎片。
    try:
        _path_buf = None
        if "_path_u" in dir() and _path_u is not None:
            try:
                _path_buf = _path_u.buffer(4.0)
            except Exception:
                _path_buf = None

        def _drop_slivers(_faces):
            _out, _nd = [], 0
            for _k, _p in _faces:
                if _k in ("forest", "veg_slow", "veg_walk",
                          "veg_fight", "under_slow",
                          "under_fight") \
                        and _p.area < 600.0 \
                        and _p.length > 0 \
                        and 2.0 * _p.area / _p.length < 6.5 \
                        and _gen._right_angle_share(_p) \
                        >= 0.30:
                    # 路缘带豁免（r69）：贴路的窄带
                    # 是真实地物（路边灌木墙/蕨丛带，
                    # q7 的 406 校准面即此类），碎条
                    # 只清林内孤立的格元碎片。
                    if _path_buf is not None \
                            and _p.intersects(_path_buf):
                        _out.append((_k, _p))
                        continue
                    _nd += 1
                    continue
                _out.append((_k, _p))
            return _out, _nd
        areas, _nd1 = _drop_slivers(areas)
        canopy_draw, _nd2 = _drop_slivers(canopy_draw)
        if _nd1 or _nd2:
            print(f"  综合：栅格碎条清除 {_nd1 + _nd2} 条"
                  f"（1 格宽碎片，地板接管）")
    except Exception as _sle:
        print(f"  综合：栅格碎条清除跳过（{_sle}）")
    try:
        # r105-V4 描摹参数法：平滑步长可由 env 覆盖（默认
        # 9.0 = 现行值，基线行为逐字不变）
        _v4_step = float(os.environ.get("ORIMAP_V4_STEP", "9.0"))
        areas, _nsm1 = _gen.smooth_raster_veg_faces(
            areas, step_m=_v4_step)
        canopy_draw, _nsm2 = _gen.smooth_raster_veg_faces(
            canopy_draw, step_m=_v4_step)
        # 影像岛面自然化（r90 自查：山顶台地床面轮廓是
        # 影像像素边界、逐点锯齿，图上读作碎黑线——与植
        # 被面同病同治）：garden/flowerbed/island 中栅格
        # 来源者（合成弧门/直角门识别）以 2 m 步长平滑；
        # OSM 矢量面顶点稀疏、双门不触发，不受影响。
        areas, _nsm3 = _gen.smooth_raster_veg_faces(
            areas, step_m=2.0,
            kinds=("garden", "flowerbed", "island"))
        if _nsm1 or _nsm2 or _nsm3:
            print(f"  综合：植被面自然化平滑 {_nsm1 + _nsm2} "
                  f"面（去锐角/小矩形台阶，定案）；影像岛面"
                  f"平滑 {_nsm3} 面")
    except Exception as _se:
        print(f"  综合：植被面自然化平滑跳过（{_se}）")
    # 绿化带整带认定（r97，定性层第一步，2026-11-20
    # 定性总纲）：贴铺装边缘的细长植被碎片先认成
    # 「一条带」，按带身份整带定级成形（景观带整带
    # 橄榄、植被带一带一色），不许分级信号把整带切
    # 成条纹/白缝（QE 两红圈对照不相符的根因）。在
    # 收官修饰之前运行，带面不再被归簇/撤碎拆散。
    # 坡度场（r100 B）：DTM 3 m 格梯度模长（升/距），
    # 供定性层带/床身份面按面均坡度加深。无低带格或
    # DTM 不可用 → slope_fn 为 None、整项跳过并日志
    # 明示（数据缺失不许静默降级，同 v6.53 教训）。
    _slope_arr = None
    if _lb_grid is not None:
        try:
            _dtm_a = np.asarray(_lb_grid.dtm3, dtype=float)
            _ok_a = _dtm_a > -900.0
            _gy_a, _gx_a = np.gradient(
                np.where(_ok_a, _dtm_a, np.nan),
                _lb_grid.d_step)
            _slope_arr = np.where(
                _ok_a, np.sqrt(_gx_a ** 2 + _gy_a ** 2),
                -999.0)
        except Exception:
            _slope_arr = None
    if _slope_arr is None:
        print("  综合：坡度加深跳过（无 DTM 覆盖，"
              "带/床面按植被单因子定级）")

    def _face_slope(_p):
        if _slope_arr is None:
            return None
        return _grid_mean(_slope_arr, _p)

    # 门槛（r100 三轮标定收定）：加深对象是带域
    # 内的带形连通片（作用域论证见 generalisation
    # _deepen_part）——弧带片 0.31、南带东段条片
    # 0.26 达门；q9 宽面片 0.178、南带西段条片
    # 0.16 不达门（西段深色是崖下位置效应）。分
    # 界取 0.22（≈12.4°）。环境变量可覆盖。
    _slope_thr = float(os.environ.get(
        "ORIMAP_SLOPE_THR", "0.22"))
    # 隔离带判据的车行域（r102）：分隔带域＝
    # org_meta 的 parking_dividers（relation 内环）；
    # 车行面域＝铺装面 ∪ 车行道中心线按（半宽＋
    # 1.5 m）外扩（Cambie 双幅是线带、无铺装面，
    # 只查面会漏检——口径见 steer 1）。
    _div_u = None
    _veh_u = None
    try:
        from shapely.geometry import \
            LineString as _LS102
        from shapely.ops import \
            unary_union as _uu102
        _div_ps = org_meta.get("parking_dividers") or []
        if _div_ps:
            _div_u = _uu102(list(_div_ps))
        _veh_ps = [p for k, p in areas if k == "paved"]
        for _pl in road_plans or []:
            if _pl.get("hw") in (
                    "footway", "path", "steps",
                    "cycleway", "bridleway",
                    "pedestrian", "corridor"):
                continue
            _hw102 = max((_pl.get("width_m") or 7.0)
                         / 2.0 + 1.5, 4.0)
            for _pc in _pl.get("pieces") or []:
                if len(_pc) >= 2:
                    _veh_ps.append(
                        _LS102(_pc).buffer(_hw102))
        if _veh_ps:
            _veh_u = _uu102(_veh_ps)
    except Exception:
        _div_u = None
        _veh_u = None
    # 护栏①路廊扣除域（r117）：与 _veh_u 同源但
    # 按记录半宽恰好缓冲（成图实绘带宽、无 +1.5
    # 余量、无 4 m 下限）——带域扣除它＝带体让出
    # 引擎自己实绘的车行道面，不多切一寸。
    _road_cut_u = None
    try:
        _rc_ps = [p for k, p in areas if k == "paved"]
        for _pl in road_plans or []:
            if _pl.get("hw") in (
                    "footway", "path", "steps",
                    "cycleway", "bridleway",
                    "pedestrian", "corridor"):
                continue
            _hw117 = max((_pl.get("width_m") or 7.0)
                         / 2.0, 0.7)
            for _pc in _pl.get("pieces") or []:
                if len(_pc) >= 2:
                    _rc_ps.append(
                        _LS102(_pc).buffer(_hw117))
        if _rc_ps:
            _road_cut_u = _uu102(_rc_ps)
    except Exception:
        _road_cut_u = None
    # 灌木场（r108）：S27（band_c3>0.28 的 27 格窗
    # 占比，口径同质地通道 _face_means_ds）供带域连
    # 通片灌木下限采样。无低带格 → shrub_fn 为 None、
    # 下限跳过并日志明示（数据缺失不静默降级）。
    _face_shrub = None
    if _lb_grid is not None \
            and os.environ.get("ORIMAP_R108_BELT", "1") != "0":
        try:
            import veg_exp_r105 as _vx108
            _D1_108, _S1_108, _mean108 = \
                _vx108._face_means_ds([], _lb_grid)
            _face_shrub = lambda _p: _mean108(_p, _S1_108)
        except Exception:
            _face_shrub = None
    if _face_shrub is None:
        print("  综合：带灌木下限跳过（无低带格覆盖或"
              "已关，带按中位定级）")
    # 探针/裁决点（与文件末 debug 探针同表）：宿主
    # 带片整片保护，带下限/剖分不碰（护面积逐字）。
    from shapely.geometry import Point as _Pt108
    _protect_pts = [_Pt108(_x, _y) for _x, _y in (
        (-73.0, 48.0), (-246.0, 46.0), (-263.0, -85.0),
        (-149.0, -145.0), (-58.0, -201.0), (-55.0, 55.0),
        (-57.0, 152.0), (163.0, 101.0), (62.0, 88.0),
        (45.0, 55.0), (35.0, 115.0))]
    try:
        areas, _belt_st = _gen.unify_green_belts(
            areas,
            slope_fn=_face_slope if _slope_arr is not None
            else None,
            slope_thr=_slope_thr,
            dividers_u=_div_u, veh_u=_veh_u,
            shrub_fn=_face_shrub,
            protect_pts=_protect_pts,
            protect_kinds={
                (-73.0, 48.0): "veg_fight",
                (-246.0, 46.0): "veg_slow",
                (-263.0, -85.0): "forest",
                (-149.0, -145.0): "veg_walk"})
        _gov.PROCS.set(
            "unify_green_belts",
            "changed" if (_belt_st.get("belts")
                          or _belt_st.get("clusters"))
            else "nochange",
            f"认定带 {_belt_st.get('belts', 0)} 条、吞入碎片 "
            f"{_belt_st.get('faces_in', 0)} 面、连接门逐条判定"
            f"（接受 {_belt_st.get('gate_accept', 0)}／比率拒 "
            f"{_belt_st.get('gate_reject', 0)}／硬面否决 "
            f"{_belt_st.get('gate_veto', 0)}）")
        if _belt_st.get("belts") or _belt_st.get("clusters"):
            print(f"  综合：绿化带整带认定 "
                  f"{_belt_st['belts']} 条（景观带橄榄 "
                  f"{_belt_st['olive']} 条、植被带整带定"
                  f"级 {_belt_st['graded']} 条，吞入碎片 "
                  f"{_belt_st['faces_in']} 面，定性在先 "
                  f"r97；r98 第二步：缘带条 "
                  f"{_belt_st.get('strips', 0)}、语境面 "
                  f"{_belt_st.get('context', 0)}、位置认"
                  f"橄榄 {_belt_st.get('olive_pos', 0)} 条；"
                  f"r100 坡度加深 "
                  f"{_belt_st.get('slope_up', 0)} 面（无采样"
                  f"跳过 {_belt_st.get('slope_skip', 0)}）")
        if _belt_st.get("gate_error"):
            print("  综合：⚠ 护栏①连接门自身异常，"
                  "本轮带分组按未设门口径执行（见 "
                  "gate_error 计数，不静默）")
        if _belt_st.get("gate_cover_missing"):
            print("  综合：⚠ 护栏①内部衔接豁免未启用"
                  "（植被覆盖并集构建失败，连接门按"
                  "无豁免口径执行，不静默）")
        elif _belt_st.get("gate_links") is not None:
            print(f"  综合：护栏①带连接门 判 "
                  f"{_belt_st.get('gate_links', 0)} 条"
                  f"新连接（接受 "
                  f"{_belt_st.get('gate_accept', 0)}、"
                  f"支撑不足拒 "
                  f"{_belt_st.get('gate_reject_ratio', 0)}、"
                  f"硬面横穿否决 "
                  f"{_belt_st.get('gate_veto_channel', 0)}、"
                  f"遮挡分出 "
                  f"{_belt_st.get('gate_occluded_split', 0)}；"
                  f"两侧长边支撑比 ≥2/3、容差 2.0 m，"
                  f"r117）")
        if _belt_st.get("road_cut_m2"):
            print(f"  综合：护栏①路廊扣除 带域让出车行"
                  f"路廊 {_belt_st['road_cut_m2']:.0f} m²"
                  f"（铺装面∪车行道记录半宽，r117）")
        if _belt_st.get("protect_kind_kept"):
            print(f"  综合：裁决点宿主片按裁决级落图 "
                  f"{_belt_st['protect_kind_kept']} 片"
                  f"（L4 裁决高于带中位推断，r117）")
        if _belt_st.get("shrub_up"):
            print(f"  综合：带灌木下限 "
                  f"{_belt_st['shrub_up']} 片 → veg_fight"
                  f"（S27≥0.20 密灌栽植带下限，r108；"
                  f"无采样跳过 "
                  f"{_belt_st.get('shrub_skip', 0)}）")
        if _belt_st.get("seg_try"):
            print(f"  综合：带分段下限 尝试 "
                  f"{_belt_st['seg_try']} 片、采用 "
                  f"{_belt_st.get('seg_floor', 0)} 片"
                  f"（未采用：全密回落 "
                  f"{_belt_st.get('seg_none_full', 0)}、"
                  f"下限不足 "
                  f"{_belt_st.get('seg_none_low', 0)}，"
                  f"r111 F4/B-05）")
        if _belt_st.get("seg_floor"):
            print(f"  综合：带分段下限 "
                  f"{_belt_st['seg_floor']} 片沿轴分段"
                  f"定级（27 m 段、段均 S27 过门段下"
                  f"限，r111 F4/B-05）")
            for _sx3, _sy3, _sa3, _sf3 in \
                    _belt_st.get("seg_list", []):
                print(f"    [seg] ({_sx3:+.0f},"
                      f"{_sy3:+.0f}) 片 {_sa3} m²、"
                      f"下限段 {_sf3} m²")
        if _belt_st.get("shield"):
            print(f"  综合：带芯面保形 "
                  f"{_belt_st['shield']} 面（410 族非成"
                  f"员面 {_belt_st.get('shield_area', 0)}"
                  f" m² 从带域扣除、保形保级，r110）")
        if _belt_st.get("median"):
            print(f"  综合：隔离带认定 "
                  f"{_belt_st['median']} 条 → 橄榄"
                  f"（garden/520，密植屏障不可跨越，"
                  f"2026-11-21 裁定）")
            for _mx, _my, _ma, _mo in \
                    _belt_st.get("median_list", []):
                print(f"    [median·带] ({_mx:+.0f},"
                      f"{_my:+.0f}) {_ma:.0f} m² "
                      f"{_mo}→garden")
        if _belt_st.get("iso_piece"):
            print(f"  综合：隔离带（带片级）认定 "
                  f"{_belt_st['iso_piece']} 片 → 橄榄"
                  f"（灌木下限片过隔离判据，"
                  f"2026-11-21 裁定）")
            for _ix2, _iy2, _ia2, _io2 in \
                    _belt_st.get("iso_list", []):
                print(f"    [iso·带片] ({_ix2:+.0f},"
                      f"{_iy2:+.0f}) {_ia2} m² "
                      f"{_io2}→garden")
        if _belt_st.get("stands"):
            print(f"  综合：缘林面带身份认定 "
                  f"{_belt_st['stands']} 面"
                  f"（整面入带组、带域限宽 30 m，"
                  f"r109）")
            for _sx3, _sy3, _sa3, _ssh3, _smw3 in \
                    _belt_st.get("stand_list", []):
                print(f"    [stand·带] ({_sx3:+.0f},"
                      f"{_sy3:+.0f}) {_sa3} m² 条占"
                      f" {_ssh3} 均宽 {_smw3} m")
        for _ox, _oy, _oa, _of, _ov in \
                _belt_st.get("olive_list", []):
            print(f"    [olive·带] ({_ox:+.0f},{_oy:+.0f}) "
                  f"{_oa} m² 景观占 {_of} via {_ov}")
    except Exception as _be:
        print(f"  综合：绿化带整带认定跳过（{_be}）")
    # 床带簇统合（r100 A，定性层语境通道）：整带认
    # 定之后独立运行——包络内床带尺度的相邻镶嵌
    # （餐厅东坡/南侧碎花）先认身份、整簇一色，
    # 只改色不改形（不差分、不切割，探针/裁决面
    # 天然安全；九轮诊断定版，见 generalisation
    # unify_bed_clusters 头注）。
    try:
        # 坡度加深不作用于床带簇（r100 B 作用域标
        # 定）：两圆标定对象都是「带」；餐厅东坡床
        # 带簇面均坡度 0.24 而成图读浅绿——床带身
        # 份的级是制图员对栽植床的综合读数、坡已
        # 含在身份里，簇再加深会整坡过深。故簇通
        # 道 slope_fn 恒 None，加深只走带通道。
        # 低带浓点占比场（r103 乙组 8 的 share_fn）：
        # 1 m 浓点（band_c3>0.28）27 m 窗占比，采样到
        # 3 m 格对齐 _grid_mean 消费。
        _s27_clu = None
        if _lb_grid is not None:
            try:
                from scipy import ndimage as _ndi_c
                _sh1_c = _ndi_c.uniform_filter(
                    (_lb_grid.band_c3 > 0.28).astype(float),
                    size=27, mode="nearest")
                _s27_clu = np.full(_lb_grid.maxh3.shape,
                                   np.nan)
                _dh_c = _lb_grid.d_half
                _st_c = _lb_grid.d_step
                for _j in range(_s27_clu.shape[0]):
                    _n_c = _dh_c - (_j + 0.5) * _st_c
                    _gj_c = int(_lb_grid.g_half - _n_c)
                    for _i in range(_s27_clu.shape[1]):
                        _e_c = -_dh_c + (_i + 0.5) * _st_c
                        _gi_c = int(_e_c + _lb_grid.g_half)
                        if 0 <= _gj_c < _sh1_c.shape[0] \
                                and 0 <= _gi_c \
                                < _sh1_c.shape[1]:
                            _s27_clu[_j, _i] = float(
                                _sh1_c[_gj_c, _gi_c])
            except Exception:
                _s27_clu = None

        def _clu_share(_p):
            if _s27_clu is None:
                return None
            return _grid_mean(_s27_clu, _p)

        areas, _clu_st = _gen.unify_bed_clusters(
            areas, slope_fn=None, slope_thr=None,
            dividers_u=_div_u, veh_u=_veh_u,
            share_fn=_clu_share if _s27_clu is not None
            else None,
            gate_slope_fn=_face_slope
            if "_face_slope" in dir()
            and _slope_arr is not None else None)
        _gov.PROCS.set(
            "unify_bed_clusters",
            "changed" if _clu_st.get("clusters")
            else "nochange",
            f"床簇 {_clu_st.get('clusters', 0)} 簇、成员 "
            f"{_clu_st.get('faces_in', 0)} 面、改色 "
            f"{_clu_st.get('recoloured', 0)} 面")
        if _clu_st.get("clusters"):
            print(f"  综合：床带簇统合 "
                  f"{_clu_st['clusters']} 簇（橄榄 "
                  f"{_clu_st['olive']}、定级 "
                  f"{_clu_st['graded']}，成员 "
                  f"{_clu_st['faces_in']} 面、改色 "
                  f"{_clu_st['recoloured']} 面，坡度加深 "
                  f"{_clu_st['slope_up']} 面，r100 定性层"
                  f"语境通道）")
        if _clu_st.get("median"):
            print(f"  综合：隔离带（床簇通道）认定 "
                  f"{_clu_st['median']} 簇 → 橄榄"
                  f"（garden/520，2026-11-21 裁定）")
            for _mx, _my, _ma, _mo in \
                    _clu_st.get("median_list", []):
                print(f"    [median·簇] ({_mx:+.0f},"
                      f"{_my:+.0f}) {_ma:.0f} m² "
                      f"{_mo}→garden")
        for _px3, _py3, _pa3, _po3 in \
                _clu_st.get("planting_list", []):
            print(f"    [栽植床·簇] ({_px3:+.0f},"
                  f"{_py3:+.0f}) {_pa3} m² "
                  f"{_po3}→garden（栽植身份橄榄，"
                  f"2026-11-21 裁定）")
        for _fx3, _fy3, _fa3, _ff3 in \
                _clu_st.get("flower_list", []):
            print(f"    [花坛·簇] ({_fx3:+.0f},"
                  f"{_fy3:+.0f}) {_fa3} m² 花坛占景观"
                  f" {_ff3} → 保持紫格不改色"
                  f"（2026-11-21 裁定）")
        for _sx2, _sy2, _sb2, _ss2 in \
                _clu_st.get("share_seen", []):
            print(f"    [簇S] ({_sx2:+.0f},{_sy2:+.0f}) "
                  f"{_sb2} S={_ss2}")
        if _clu_st.get("share_cap"):
            print(f"  综合：床簇低带证据封顶 "
                  f"{_clu_st['share_cap']} 簇 →406 上限"
                  f"（浓点占比 <0.05，r103 乙组 8）")
            for _sx, _sy, _so, _ss in \
                    _clu_st.get("share_cap_list", []):
                print(f"    [封顶] ({_sx:+.0f},{_sy:+.0f}) "
                      f"{_so}→veg_slow（S={_ss}）")
        for _ox, _oy, _oa, _of, _ov in \
                _clu_st.get("olive_list", []):
            print(f"    [olive·簇] ({_ox:+.0f},{_oy:+.0f}) "
                  f"{_oa} m² 景观占 {_of} via {_ov}")
    except Exception as _ce:
        print(f"  综合：床带簇统合跳过（{_ce}）")
    # 园内床身份回切（r111 F5，B-04/B-12）：林分判级
    # 在花园源面上叠覆的植被面回判 garden/flowerbed
    # 身份（诊断与限度见 generalisation 函数注）。
    try:
        if os.environ.get("ORIMAP_R111_F5", "1") != "0":
            from shapely.geometry import \
                Point as _PtF5
            from shapely.ops import \
                unary_union as _uuF5
            _g_ps = [p for _lst in (areas, canopy_draw)
                     for k, p in _lst if k == "garden"
                     and p is not None
                     and not p.is_empty]
            _f_ps = [p for _lst in (areas, canopy_draw)
                     for k, p in _lst
                     if k == "flowerbed"
                     and p is not None
                     and not p.is_empty]
            _g_u = _uuF5(_g_ps) if _g_ps else None
            _f_u = _uuF5(_f_ps) if _f_ps else None
            _protF5 = _uuF5(
                [_PtF5(-99.0, 24.0).buffer(20.0),
                 _PtF5(-258.0, -65.0).buffer(18.0)]
                + [_PtF5(_x, _y).buffer(15.0)
                   for _x, _y in ((-73.0, 48.0),
                                   (-246.0, 46.0),
                                   (-263.0, -85.0),
                                   (-149.0, -145.0),
                                   (-58.0, -201.0))])
            areas, _f5_st = \
                _gen.garden_overlay_recut(
                    areas, _g_u, _f_u, _protF5)
            canopy_draw, _f5_st2 = \
                _gen.garden_overlay_recut(
                    canopy_draw, _g_u, _f_u, _protF5)
            _f5_n = _f5_st["flips"] + _f5_st2["flips"]
            if _f5_n:
                print(f"  综合：园内床身份回切 "
                      f"{_f5_n} 面（areas "
                      f"{_f5_st['flips']}＋冠层 "
                      f"{_f5_st2['flips']}），回判面积 "
                      f"{_f5_st['area'] + _f5_st2['area']:.0f}"
                      f" m²（r111 F5）")
                for _fx5 in _f5_st["list"] \
                        + _f5_st2["list"]:
                    print(f"    [recut] "
                          f"({_fx5[0]:+.0f},"
                          f"{_fx5[1]:+.0f}) "
                          f"{_fx5[2]}→{_fx5[3]} "
                          f"{_fx5[4]} m²")
    except Exception as _f5e:
        print(f"  综合：园内床身份回切跳过（{_f5e}）")
    # 隔离带·分隔带单面通道（r102 补）：停车场分隔
    # 带上的栽植面多是单独小面（实测 38–359 m²，
    # 沿分车带成串），不进带/簇分组——unify 两通道
    # 结构上够不着（首两渲清单里停车场内命中为
    # 零）。两条判据：
    #  A 分隔带域：栽植面 ≥50% 落在 relation 内环
    #    域内（QE 实测零命中——东侧内环岛经 r96 影
    #    像核实多为铺装面、南排栽植行在 OSM 里不是
    #    内环，域内无栽植面，如实保留此通道）；
    #  B 铺装环抱（已试、已撤，r102 第四渲实测）：
    #    「面 ≤600 m²＋环带铺装 ≥55%＋长条/深环抱」
    #    命中 24 面，其中 8 面是停车场分车带行（真
    #    命中），但 7 面是山顶广场/平台栽植床（误
    #    纳）——山顶铺装系统把停车场与广场并成一
    #    个面，面级几何分不开车行域与步行域；OSM
    #    停车多边形又不覆盖该场中段（分车带行距
    #    任一 parking 多边形 15–60 m）。无可靠门
    #    不落图：B 撤下，分车带行列为已知缺口，
    #    正解是给铺装系统加停车子系统身份层（后
    #    续轮），不在本轮硬凑。
    # 判据 A 命中者身份即隔离带栽植，给 410 下限
    # （与带/簇通道同一裁定，2026-11-20 18:26）。
    if _div_u is not None:
        try:
            _md_n = 0
            _md_out = []
            for _k, _p in areas:
                _hit = False
                if _k in ("forest", "veg_slow",
                          "veg_walk", "park", "garden",
                          "under_slow") \
                        and _p is not None \
                        and not _p.is_empty:
                    try:
                        if _p.intersection(_div_u).area \
                                >= 0.5 * _p.area:
                            _hit = True
                    except Exception:
                        _hit = False
                if _hit:
                    _mc = _p.centroid
                    print(f"    [median·单面] "
                          f"({_mc.x:+.0f},"
                          f"{_mc.y:+.0f}) "
                          f"{_p.area:.0f} m² "
                          f"{_k}→garden")
                    _md_out.append(("garden", _p))
                    _md_n += 1
                else:
                    _md_out.append((_k, _p))
            if _md_n:
                areas = _md_out
                print(f"  综合：隔离带（分隔带单面）"
                      f"认定 {_md_n} 面 → 橄榄"
                      f"（garden/520，2026-11-21"
                      f" 裁定）")
        except Exception as _mde:
            print(f"  综合：隔离带单面通道跳过"
                  f"（{_mde}）")
    # 车行域/分隔带域只服务定性层，用完释放
    # （终局阶段内存紧张，r102 首渲教训）。
    _div_u = None
    _veh_u = None
    # 植被收官修饰（r94，Lijian 定案：AI 出马修饰绿
    # 植——同类碎片归簇、孤立极小面撤除、密顶点面
    # 圆角收边；图面美观不零碎）。在全部判级/裁决/
    # 差分之后、绘图之前执行，路径走廊优先。
    try:
        areas, _fin_st = _gen.refine_veg_finish(
            areas,
            _path_u if "_path_u" in dir() else None,
            # r105-V4 描摹参数法：归簇/撤碎门可由 env 覆盖
            # （默认 150/6/40 = 现行定版值，基线逐字不变）
            merge_below=float(os.environ.get(
                "ORIMAP_V4_MERGE_BELOW", "150")),
            merge_gap=float(os.environ.get(
                "ORIMAP_V4_MERGE_GAP", "6")),
            drop_below=float(os.environ.get(
                "ORIMAP_V4_DROP_BELOW", "40")))
        if _fin_st["merged"] or _fin_st["dropped"] \
                or _fin_st["smoothed"] \
                or _fin_st.get("widened"):
            print(f"  综合：植被收官修饰 归簇 "
                  f"{_fin_st['merged']} 处、撤孤立碎片 "
                  f"{_fin_st['dropped']} 面、圆角收边 "
                  f"{_fin_st['smoothed']} 面、隔离带加宽 "
                  f"{_fin_st.get('widened', 0)} 处（AI 修"
                  f"饰，r94 定案）")
    except Exception as _fe:
        print(f"  综合：植被收官修饰跳过（{_fe}）")

    # 终局铺装系统并集＋内嵌斑块吸收＋道路裁线
    # （r99，Lijian 2026-11-20 三度点名山顶综合体
    # 「没变化」：道路融合平面没好、餐厅门口绿植带
    # 杂乱、细黑线依然存在）。根因（缺陷 1）：此前
    # 融合/吸收各工序都在中间态几何上逐面判定、只并
    # 填充——吸收按「单个平面 ≥90%」判，跨两面的路判
    # 不进；被豁免留下的带符号路（缘边豁免 r78/通路
    # 豁免 r92）整段在平面内时，绘制段 _split_plane
    # 只有「穿界」分支、「全在面内」的 piece 连套边
    # 整带压在平面上（圆盘环路/西进口/南下行路读作
    # 独立道路）；v6.50 路带并入只并填充、路段本体
    # 仍留 roads。修法落在最终几何上一次做完：①景
    # 观语境内嵌碎花斑块并入包围类（床带整片）；
    # ②全部铺装面按连通系统真并集＋轮廓开闭清理，
    # 并集面即落图面、只描外轮廓；③道路绘制计划
    # （road_plans 的 pieces 才是绘制真相）按并集裁
    # 线：全在界内者删、穿界者留界外段＋2 m 短桩走
    # 既有接缝处理。
    try:
        from shapely.ops import unary_union as _uu99
        _pv_pre = [p for k, p in areas if k == "paved"]
        _paved_u99 = _uu99(_pv_pre) if _pv_pre else None
        _env99 = None
        try:
            _env_src = list(_pv_pre) + list(buildings)
            if _env_src:
                _env99 = _uu99(_env_src).buffer(30.0)
        except Exception:
            _env99 = None
        areas, _abs_st = _gen.absorb_enclosed_patches(
            areas, _paved_u99, _env99)
        if _abs_st["absorbed"] or _abs_st.get("absorbed2"):
            print(f"  综合：景观带碎花吸收 内嵌 "
                  f"{_abs_st['absorbed']} 处 "
                  f"{_abs_st['pairs']}、床尺度多数决 "
                  f"{_abs_st.get('absorbed2', 0)} 处 "
                  f"{_abs_st.get('pairs2', {})}"
                  f"（共 {_abs_st['area']:.0f} m² 并入"
                  f"主导类，床带整片，r99）")
        if os.environ.get("ORIMAP_DEBUG_ABSORB"):
            for _dg in _abs_st.get("diag", []):
                print(f"  吸收诊断 {_dg}")
        areas, _paved_u99, _uni_st = \
            _gen.unify_paved_systems(areas)
        if _uni_st["systems"]:
            print(f"  综合：铺装系统终局并集 "
                  f"{_uni_st['systems']} 个系统"
                  f"（{_uni_st['faces_in']} 面 → "
                  f"{_uni_st['faces_out']} 面，轮廓清理 "
                  f"{_uni_st['cleaned']}、回退 "
                  f"{_uni_st['fallback']}、碎片清除 "
                  f"{_uni_st['sliver_area']:.0f} m²，"
                  f"r99）")
        if _paved_u99 is not None:
            _clip_st = _gen.clip_road_plans(
                road_plans, _paved_u99)
            if _clip_st["touched"]:
                print(f"  综合：道路按铺装系统裁线 "
                      f"触及 {_clip_st['touched']} 段、"
                      f"整段删除 {_clip_st['dropped']} "
                      f"段、保留界外段 "
                      f"{_clip_st['kept_parts']} 段"
                      f"（系统内不落线，r99）")
    except Exception as _r99e:
        print(f"  综合：终局铺装并集跳过（{_r99e}）")

    # 崖下带下限·终局时点（r102 第三时点）：南带西段
    # 白面在还原后仍被「冠层升面」等晚出工序新生成——
    # 前两时点（陡岸通则后/还原后）都够不着它。下限是
    # 位置证据、不因工序晚出而失效，故在全部面工序完
    # 成后（铺装并集之后、绘图之前）对 areas 与
    # canopy_draw 再跑一遍（已 ≥408 与保护域自动跳
    # 过，幂等）。保护域同前：裁决盘＋探针缓冲。
    try:
        if _lb_grid is not None:
            _ff3 = _lbm.cliff_foot_floor_faces(_lb_grid)
            if _ff3:
                from shapely.geometry import \
                    Point as _Pt_cf3
                _cf_prot3 = [
                    _Pt_cf3(-99.0, 24.0).buffer(20.0),
                    _Pt_cf3(-258.0, -65.0).buffer(18.0)]
                _cf_prot3 += [
                    _Pt_cf3(_qx, _qy).buffer(15.0)
                    for _qx, _qy in (
                        (-73.0, 48.0), (-246.0, 46.0),
                        (-263.0, -85.0), (-149.0, -145.0),
                        (-58.0, -201.0))]
                _veg_ff3 = ("forest", "veg_slow",
                            "veg_walk", "veg_fight",
                            "under_slow", "under_fight")
                _a_rec3 = [{"kind": _k, "poly": _p,
                            "evidence": ""}
                           for _k, _p in areas
                           if _k in _veg_ff3]
                _a_add3, _a_st3 = \
                    _lbm.apply_cliff_foot_floor(
                        _a_rec3, _ff3, _cf_prot3,
                        dense_polys=getattr(
                            _lb_grid, "_cf_core_dense",
                            None),
                        complex_polys=getattr(
                            _lb_grid, "_cf_complex",
                            None))
                if _a_st3["converted"] or \
                        _a_st3["split"]:
                    areas = [(_k, _p) for _k, _p in areas
                             if _k not in _veg_ff3] + \
                        [(_r["kind"], _r["poly"])
                         for _r in _a_rec3] + \
                        [(_r["kind"], _r["poly"])
                         for _r in _a_add3]
                _c_rec3 = [{"kind": _k, "poly": _p,
                            "evidence": ""}
                           for _k, _p in canopy_draw
                           if _k in _veg_ff3]
                _c_add3, _c_st3 = \
                    _lbm.apply_cliff_foot_floor(
                        _c_rec3, _ff3, _cf_prot3,
                        dense_polys=getattr(
                            _lb_grid, "_cf_core_dense",
                            None),
                        complex_polys=getattr(
                            _lb_grid, "_cf_complex",
                            None))
                if _c_st3["converted"] or \
                        _c_st3["split"]:
                    canopy_draw = \
                        [(_k, _p) for _k, _p in canopy_draw
                         if _k not in _veg_ff3] + \
                        [(_r["kind"], _r["poly"])
                         for _r in _c_rec3] + \
                        [(_r["kind"], _r["poly"])
                         for _r in _c_add3]
                _ff3_n = (_a_st3["converted"]
                          + _a_st3["split"]
                          + _c_st3["converted"]
                          + _c_st3["split"])
                if _ff3_n:
                    print(f"  综合：崖下带下限·终局时点 "
                          f"命中 {_ff3_n} 面、下限面积 "
                          f"{_a_st3['area'] + _c_st3['area']:.0f}"
                          " m² → ≥408（r102）")
                    for _hx, _hy, _hk, _ha, _hfa in \
                            _a_st3["hits"] + _c_st3["hits"]:
                        print(f"    [clifffloor3] "
                              f"({_hx:+.0f},{_hy:+.0f}) "
                              f"{_hk}→408 面 {_ha:.0f} "
                              f"m²、下限 {_hfa:.0f} m²")
    except Exception as _ff3e:
        print(f"  综合：崖下带下限·终局时点跳过"
              f"（{_ff3e}）")

    # 终局拆簇（r102，Lijian 2026-11-20 18:27 点名：
    # 植被连成片）：拆簇判定在最终植被几何上再执行
    # 一遍——中段鞍部切分的成果会被下游统合/回填重
    # 新糊片，终局几何才是读者看到的几何（同 r74
    # 基底重差分教训）。作用域仅自然林地：带/床簇
    # 身份域（本轮 unify 的 stats.domain）≥50% 覆盖
    # 的面豁免；含裁决/探针点的面不拆。只作用于
    # 公园语境（_wild 森林帧的连通林分是常态，不拆）。
    try:
        if not _wild and "_share_sv" in dir() \
                and _share_sv is not None:
            if "_fx0" not in dir() and "_lbv_field" in dir():
                _fx0, _fy0, _fcs = _lbv_field[1], \
                    _lbv_field[2], _lbv_field[3]
            _sv102 = _share_sv
            _fp_cache = {}

            def _field_poly102(thr, _sv=_sv102,
                               _x0=_fx0, _y0=_fy0,
                               _cs=_fcs):
                # 阈值只有三档（鞍部表），按阈值缓存
                # 整场多边形——逐面重建会在终局阶段
                # 把内存顶爆（首渲 r102 在此被 OOM
                # 杀，无 traceback）。行程合并建盒：
                # 同行连续 True 段合成一个盒，几何
                # 与逐格并集完全一致、盒数少一个量级。
                if thr in _fp_cache:
                    return _fp_cache[thr]
                _sel = _sv > thr
                if not _sel.any():
                    _fp_cache[thr] = None
                    return None
                _boxes = []
                for _rr in range(_sel.shape[0]):
                    _row = _sel[_rr]
                    _cc2 = 0
                    while _cc2 < _row.shape[0]:
                        if _row[_cc2]:
                            _c0 = _cc2
                            while _cc2 < _row.shape[0] \
                                    and _row[_cc2]:
                                _cc2 += 1
                            _boxes.append(box(
                                _x0 + _c0 * _cs,
                                _y0 + _rr * _cs,
                                _x0 + _cc2 * _cs,
                                _y0 + (_rr + 1) * _cs))
                        else:
                            _cc2 += 1
                from shapely.ops import \
                    unary_union as _uu_fp
                _u = _uu_fp(_boxes)
                _fp_cache[thr] = _u
                return _u

            from shapely.ops import \
                unary_union as _uu_ss
            _ident_ps = []
            for _stx in (_belt_st, _clu_st):
                _dm = (_stx or {}).get("domain")
                if _dm is not None and not _dm.is_empty:
                    _ident_ps.append(_dm)
            _ident_u = _uu_ss(_ident_ps) \
                if _ident_ps else None
            from shapely.geometry import \
                Point as _Pt_ss
            _prot_ss = [
                _Pt_ss(-99.0, 24.0).buffer(20.0),
                _Pt_ss(-258.0, -65.0).buffer(18.0)]
            _prot_ss += [
                _Pt_ss(_qx, _qy).buffer(15.0)
                for _qx, _qy in (
                    (-73.0, 48.0), (-246.0, 46.0),
                    (-263.0, -85.0), (-149.0, -145.0),
                    (-58.0, -201.0))]
            _prot_u_ss = _uu_ss(_prot_ss)
            areas, _ss_st = _gen.final_sheet_split(
                areas, _field_poly102,
                exempt_u=_ident_u, protect_u=_prot_u_ss)
            canopy_draw, _ss_st2 = \
                _gen.final_sheet_split(
                    canopy_draw, _field_poly102,
                    exempt_u=_ident_u,
                    protect_u=_prot_u_ss)
            _ss_n = _ss_st["split"] + _ss_st2["split"]
            if _ss_n or _ss_st["exempt"] \
                    or _ss_st2["exempt"]:
                print(f"  综合：终局拆簇 拆 "
                      f"{_ss_n} 面（areas "
                      f"{_ss_st['split']}＋冠层 "
                      f"{_ss_st2['split']}），景观身份豁免 "
                      f"{_ss_st['exempt'] + _ss_st2['exempt']}"
                      f" 面、探针/裁决护栏 "
                      f"{_ss_st['protected'] + _ss_st2['protected']}"
                      f" 面（自然林地最终几何再切分，r102）")
                for _sx, _sy, _sa, _sk, _sn in \
                        _ss_st["list"] + _ss_st2["list"]:
                    print(f"    [sheetsplit] "
                          f"({_sx:+.0f},{_sy:+.0f}) "
                          f"{_sk} {_sa:.0f} m² → "
                          f"{_sn} 片")
    except Exception as _sse:
        print(f"  综合：终局拆簇跳过（{_sse}）")

    # 地面身份终局判读＋带体收束＋分车带行＋q8 裁决
    # （r103 纠错轮：甲组 1/2/3、乙组 6/11）。顺序在
    # 终局拆簇之后、落图之前——身份判读必须落在最终
    # 几何上（r74/r102 教训）。仅公园语境（not
    # _wild）：森林帧连片林分是常态，地面默认林地。
    try:
        if not _wild and _lb_grid is not None:
            from scipy import ndimage as _ndi_g
            from shapely.ops import \
                unary_union as _uu_g
            from shapely.geometry import \
                Point as _Pt_g
            _mh_g = _lb_grid.maxh3
            _can_g = ((_mh_g >= 2.0)
                      & (_mh_g > -900.0)).astype(float)
            _d27_g = _ndi_g.uniform_filter(
                _can_g, size=9, mode="nearest")
            _sh1_g = _ndi_g.uniform_filter(
                (_lb_grid.band_c3 > 0.28).astype(float),
                size=27, mode="nearest")
            _s27_g = np.full(_mh_g.shape, np.nan)
            _dh_g = _lb_grid.d_half
            _st_g = _lb_grid.d_step
            for _j in range(_s27_g.shape[0]):
                _n_g = _dh_g - (_j + 0.5) * _st_g
                _gj_g = int(_lb_grid.g_half - _n_g)
                for _i in range(_s27_g.shape[1]):
                    _e_g = -_dh_g + (_i + 0.5) * _st_g
                    _gi_g = int(_e_g + _lb_grid.g_half)
                    if 0 <= _gj_g < _sh1_g.shape[0] \
                            and 0 <= _gi_g < _sh1_g.shape[1]:
                        _s27_g[_j, _i] = float(
                            _sh1_g[_gj_g, _gi_g])
            _dtm_g = np.where(_lb_grid.dtm3 > -900.0,
                              _lb_grid.dtm3, np.nan)
            _gy_g, _gx_g = np.gradient(_dtm_g,
                                       _lb_grid.d_step)
            _slope_g = np.hypot(_gx_g, _gy_g)
            def _gm103(_p):
                return (_grid_mean(_d27_g, _p),
                        _grid_mean(_s27_g, _p),
                        _grid_mean(_slope_g, _p))

            _ident_ps = []
            for _stx in (_belt_st, _clu_st):
                _dm = (_stx or {}).get("domain")
                if _dm is not None and not _dm.is_empty:
                    _ident_ps.append(_dm)
            _ident_g = _uu_g(_ident_ps) if _ident_ps \
                else None
            _prot_g = _uu_g(
                [_Pt_g(-99.0, 24.0).buffer(20.0),
                 _Pt_g(-258.0, -65.0).buffer(18.0)]
                + [_Pt_g(_qx, _qy).buffer(15.0)
                   for _qx, _qy in (
                       (-73.0, 48.0), (-246.0, 46.0),
                       (-263.0, -85.0), (-149.0, -145.0),
                       (-58.0, -201.0))])
            # L4 地面身份裁决域（r103）：采石碗西壁
            # ——Lijian 蓝圈（2026-11-18 起）＋
            # 2026-11-20 18:28「你的白色是原图的棕
            # 色」点名；该坡 D/S/坡/TPI 全部场判据
            # 与山顶北缘带重合（r103 三轮标定），遥
            # 感证据（密针叶＋密低带）与成图身份
            # （开敞草坡＋散树）冲突时，按体系 L4
            # 以裁决为准。域界：碗体西壁（花园西
            # 缘 −155 以西留 rim 脊带给位置通道）。
            from shapely.geometry import \
                Polygon as _Poly_g
            _bowl_g = _Poly_g([(-312.0, -48.0),
                               (-156.0, -48.0),
                               (-156.0, 138.0),
                               (-312.0, 138.0)])
            _r112_watch(areas, "地面判读前")
            _r112_stage_dump("pre_pg", areas, canopy_draw)
            _gov.TRACE.snapshot("pre_pg", areas, canopy_draw)
            # 草坪硬锁·先定（r121，Lijian 2026-11-22
            # 20:36「树冠和草坪分不清吗？」）：地面身份
            # 先定且锁定——OSM 草地（open 面，制图员
            # 的地面标注）并成锁并集；地面判读内重叠
            # ≥50% 的面不得被冠层/低带证据留绿。锁的
            # 全集（＋本次退地面）在判读后汇总，交下
            # 游质地与冠层扫尾执法。正射影像草坪读数
            # （方案二）落地后接入同一并集。
            _turf_lock_u = None
            try:
                from shapely.ops import unary_union as _uu_tl
                _tl_open = [_p for _k, _p in areas
                            if _k == "open" and _p is not None
                            and not _p.is_empty]
                if _tl_open:
                    _turf_lock_u = _uu_tl(_tl_open)
                    print(f"  综合：草坪锁先定 OSM 草地 "
                          f"{len(_tl_open)} 面/"
                          f"{_turf_lock_u.area:.0f} m²")
            except Exception as _tl_e:
                _turf_lock_u = None
                print(f"  综合：草坪锁先定失败（{_tl_e}）"
                      "——锁未建，下游不执法")
            areas, _pg_st = _gen.park_open_ground(
                areas, _gm103, protect_u=_prot_g,
                exempt_u=_ident_g, to_park=True,
                open_u=_bowl_g, turf_lock_u=_turf_lock_u)
            canopy_draw, _pg_st2 = _gen.park_open_ground(
                canopy_draw, _gm103, protect_u=_prot_g,
                exempt_u=_ident_g, to_park=False,
                open_u=_bowl_g, turf_lock_u=_turf_lock_u)
            # 锁全集：先定并集 ＋ 本次终局退地面。
            try:
                from shapely.ops import unary_union as _uu_tl2
                _tl_all = []
                if _turf_lock_u is not None:
                    _tl_all.append(_turf_lock_u)
                for _pg in (_pg_st, _pg_st2):
                    _tl_all += list(
                        _pg.get("turf_polys", []))
                if _tl_all:
                    _turf_lock_u = _uu_tl2(_tl_all)
                    print(f"  综合：草坪锁全集 "
                          f"{_turf_lock_u.area:.0f} m²"
                          f"（先定＋退地 "
                          f"{_pg_st.get('turf_locked', 0) + _pg_st2.get('turf_locked', 0)}"
                          f" 面由锁直接退地）")
            except Exception as _tl_e2:
                print(f"  综合：草坪锁全集汇总失败（{_tl_e2}）")
            _r112_watch(areas, "地面判读后")
            if _pg_st["dissolved"] or _pg_st2["dissolved"]:
                print(f"  综合：地面身份终局判读 退开阔地 "
                      f"{_pg_st['dissolved']} 面"
                      f"（{_pg_st['area']:.0f} m²）＋冠层记录"
                      f"撤 {_pg_st2['dissolved']} 条"
                      f"（{_pg_st2['area']:.0f} m²），保留 "
                      f"{_pg_st['kept']} 面（公园地面默认 "
                      f"401、林地身份凭证据，r103 甲组 1；"
                      f"其中 L4 裁决域退地 "
                      f"{_pg_st.get('verdict_open', 0) + _pg_st2.get('verdict_open', 0)}"
                      f" 面）")
                for _dx, _dy, _dk, _da, _dd, _ds in \
                        _pg_st["list"][:30]:
                    print(f"    [退地] ({_dx:+.0f},"
                          f"{_dy:+.0f}) {_dk} {_da} m² "
                          f"D={_dd} S={_ds}")
            _r112_stage_dump("post_pg", areas, canopy_draw)
            _gov.TRACE.snapshot("post_pg", areas, canopy_draw)
            _fw_n = _pg_st.get("fwd_kept", 0) \
                + _pg_st2.get("fwd_kept", 0)
            if _fw_n:
                print(f"  综合：地面判读连通护栏前移 保留 "
                      f"{_fw_n} 面"
                      f"（{_pg_st.get('fwd_kept_area', 0.0) + _pg_st2.get('fwd_kept_area', 0.0):.0f}"
                      f" m² 林缘面消解前贴靠林分体、免退"
                      f"地，r112 ⑲/F7 同口径前移）")
                for _fx in _pg_st.get(
                        "fwd_list", []) \
                        + _pg_st2.get("fwd_list", []):
                    print(f"    [前移保留] ({_fx[0]:+.0f},"
                          f"{_fx[1]:+.0f}) {_fx[2]} "
                          f"{_fx[3]} m²")
            _rs_n = _pg_st.get("rescued", 0) \
                + _pg_st2.get("rescued", 0)
            if _rs_n:
                print(f"  综合：地面判读连通护栏 救援 "
                      f"{_rs_n} 面"
                      f"（{_pg_st.get('rescued_area', 0.0) + _pg_st2.get('rescued_area', 0.0):.0f}"
                      f" m² 林缘面贴靠保留林分体、免退"
                      f"地，r111 F7/B-02）")
                for _rx in _pg_st.get(
                        "rescued_list", []) \
                        + _pg_st2.get("rescued_list",
                                      []):
                    print(f"    [救援] ({_rx[0]:+.0f},"
                          f"{_rx[1]:+.0f}) {_rx[2]} "
                          f"{_rx[3]} m²")
            # 乙组 6＋甲组 2 边缘软化：影像岛/退地面以
            # 栅格签名识别后平滑（人工地物不在 kinds
            # 内，硬边不动）。
            areas, _is_n = _gen.smooth_raster_veg_faces(
                areas, kinds=("park", "garden", "island"))
            if _is_n:
                print(f"  综合：岛/退地面边缘软化 {_is_n} "
                      f"面（栅格阶梯边→自然曲线，r103）")
            # 斑点清除：<40 m²、无灌木证据、四周 ≥80%
            # 已是开阔地的残绿点退地（簇归并后个体消
            # 解的地面侧对应物）。
            try:
                _park_u = _uu_g(
                    [p for k, p in areas
                     if k in ("park", "garden")
                     and p is not None and not p.is_empty])
                _veg_k = ("forest", "veg_slow", "veg_walk",
                          "veg_fight", "under_slow",
                          "under_fight")
                _sp_out, _sp_n = [], 0
                for _k, _p in areas:
                    if _k in _veg_k and _p is not None \
                            and not _p.is_empty \
                            and _p.area < 40.0 \
                            and _p.intersection(
                                _prot_g).area <= 1.0 \
                            and (_ident_g is None
                                 or _p.intersection(
                                     _ident_g).area
                                 < 0.5 * _p.area):
                        _ring = _p.buffer(6.0).difference(_p)
                        _ms = _gm103(_p)
                        if _ring.area > 0 and (
                                _ms[1] is None
                                or _ms[1] < 0.30) \
                                and _ring.intersection(
                                    _park_u).area \
                                >= 0.8 * _ring.area:
                            _sp_out.append(("park", _p))
                            _sp_n += 1
                            continue
                    _sp_out.append((_k, _p))
                if _sp_n:
                    areas = _sp_out
                    print(f"  综合：开阔地残绿斑点退地 "
                          f"{_sp_n} 处（r103 甲组 2）")
            except Exception as _spe:
                print(f"  综合：斑点清除跳过（{_spe}）")
            # 带体收束（甲组 2：南带下缘锯齿＋带内下限）
            _belt_g = (_belt_st or {}).get("domain")
            areas, _bc_st = _gen.belt_consolidate(
                areas, _belt_g)
            canopy_draw, _bc_st2 = _gen.belt_consolidate(
                canopy_draw, _belt_g)
            if _bc_st["closed"] or _bc_st["floored"]:
                print(f"  综合：带体收束 闭合 "
                      f"{_bc_st['closed'] + _bc_st2['closed']}"
                      f" 面、下限抬级 "
                      f"{_bc_st['floored'] + _bc_st2['floored']}"
                      f" 面（平滑实带，r103 甲组 2）")
            # 陈旧切口修复（r103）：底面再差分（r74，
            # 在整带认定之前执行）按当时覆盖集闭合扣
            # 底；本轮 W1 退地后，部分切口（±9 m 闭
            # 合桥与被退面足迹）再无任何面覆盖，露白
            # 成齿（东坡/南带下缘/POND 条纹实证）。
            # 差分块已把当时覆盖集存入 _rediff_cov103
            # ——陈旧区＝旧覆盖 − 现覆盖（同口径闭
            # 合）− 现一切面（含建筑），≥5 m² 者以
            # park 底面补回。再差分本块不搬位：搬后
            # 整带/床簇分组输入漂移、q6 斑块消失
            # （r103 v2 实证，已回退）。
            try:
                if "_rediff_cov103" in dir() \
                        and _rediff_cov103 is not None:
                    _veg_now = [p for k, p in areas
                                if k in ("forest", "veg_slow",
                                         "veg_walk",
                                         "veg_fight",
                                         "under_slow",
                                         "under_fight")
                                and p is not None
                                and not p.is_empty]
                    _cov_now = _uu_g(_veg_now).buffer(
                        9.0).buffer(-9.0) if _veg_now \
                        else None
                    _all_now = [p for k, p in areas
                                if p is not None
                                and not p.is_empty]
                    _all_now += [b for b in buildings
                                 if b is not None
                                 and not b.is_empty]
                    _all_u = _uu_g(_all_now)
                    _stale = _rediff_cov103
                    if _cov_now is not None:
                        _stale = _stale.difference(_cov_now)
                    _stale = _stale.difference(_all_u)
                    _n_st = 0
                    _a_st = 0.0
                    for _q in _gen._polygonal_parts(
                            _stale):
                        if _q.area >= 5.0:
                            areas.append(("park", _q))
                            _n_st += 1
                            _a_st += _q.area
                    if _n_st:
                        print(f"  综合：陈旧切口修复 "
                              f"{_n_st} 处（{_a_st:.0f} m²"
                              f" 底面补回，r103）")
            except Exception as _ste:
                print(f"  综合：陈旧切口修复跳过（{_ste}）")
            # 停车子系统分车带行（甲组 3）
            try:
                if "_paved_u99" in dir() \
                        and _paved_u99 is not None:
                    _pv_g = _paved_u99
                else:
                    _pv_g = _uu_g(
                        [p for k, p in areas if k == "paved"
                         and p is not None
                         and not p.is_empty])
                _pk_parts = list(
                    org_meta.get("parking_polys") or [])
                _pk_parts += list(
                    org_meta.get("parking_dividers") or [])
                if _pk_parts and _pv_g is not None:
                    # 子系统＝停车多边形 20 m 围裙带（不
                    # ∩ 铺装：栽植行本身非铺装，∩ 后行
                    # 面质心永不入内，r103 首渲实证）。
                    _sub_g = _uu_g(
                        [p.buffer(20.0)
                         for p in _pk_parts])
                    areas, _pr_st = \
                        _gen.parking_divider_rows(
                            areas, _sub_g, _pv_g,
                            exempt_u=_ident_g)
                    print(f"  综合：停车子系统 "
                          f"{_sub_g.area:.0f} m²，分车带行"
                          f"候选过尺 {_pr_st['stage_size']}、"
                          f"身份域豁免 {_pr_st['stage_exempt']}"
                          f"、子系统外 {_pr_st['stage_sub']}、"
                          f"环抱不足 {_pr_st['stage_ring']}"
                          f"（r103 甲组 3 诊断）")
                    for _wx, _wy, _wk, _wa, _ws in \
                            _pr_st.get("watch", []):
                        print(f"    [行追踪] ({_wx:+.0f},"
                              f"{_wy:+.0f}) {_wk} {_wa} m² "
                              f"→ {_ws}")
                    if _pr_st["rows"]:
                        print(f"  综合：停车分车带栽植行 "
                              f"{_pr_st['rows']} 面 →橄榄"
                              f"（garden/520，隔离带裁定"
                              f" 2026-11-21；原 r103 甲组"
                              f" 3 的 410 表达）")
                        for _rx, _ry, _rk, _ra, _rc in \
                                _pr_st["list"]:
                            print(f"    [分车带行] "
                                  f"({_rx:+.0f},{_ry:+.0f}) "
                                  f"{_rk} {_ra} m² "
                                  f"环抱 {_rc}")
            except Exception as _pre:
                print(f"  综合：分车带行跳过（{_pre}）")
            # q8 裁决落定（乙组 11，L4 实勘 405）：只
            # 动含 q8 点的判读面——整面 ≤2,500 m² 整
            # 面改判；大面只切点周 25 m 圆盘。作用域
            # 不出该面（q7/q9 各有保护域与身份域）。
            try:
                _q8 = _Pt_g(-263.0, -85.0)
                _q8d = _q8.buffer(25.0)
                _veg_k2 = ("forest", "veg_slow",
                           "veg_walk", "veg_fight",
                           "under_slow", "under_fight")

                def _q8_fix(_lst):
                    _out, _n = [], 0
                    for _k, _p in _lst:
                        if _k in _veg_k2 \
                                and _p is not None \
                                and not _p.is_empty \
                                and _p.contains(_q8):
                            if _p.area <= 2500.0:
                                _out.append(("forest", _p))
                                _n += 1
                                continue
                            _rest = _p.difference(_q8d)
                            for _q in \
                                    _gen._polygonal_parts(
                                            _p.intersection(
                                                _q8d)):
                                _out.append(("forest", _q))
                            for _q in \
                                    _gen._polygonal_parts(
                                            _rest):
                                if _q.area >= 5.0:
                                    _out.append((_k, _q))
                            _n += 1
                            continue
                        _out.append((_k, _p))
                    return _out, _n

                areas, _q8_n = _q8_fix(areas)
                canopy_draw, _q8_n2 = _q8_fix(canopy_draw)
                if _q8_n or _q8_n2:
                    print(f"  综合：q8 裁决落定 405 "
                          f"{_q8_n + _q8_n2} 面（L4 实勘"
                          f"裁决通道，作用域限 q8 判读"
                          f"面，r103 乙组 11）")
            except Exception as _q8e:
                print(f"  综合：q8 裁决跳过（{_q8e}）")
    except Exception as _pge:
        print(f"  综合：地面身份终局判读跳过（{_pge}）")

    # 无低带降级口径（T-9 裁定，2026-11-20，场地
    # 分野）：forest 帧且无 npz 低带覆盖时，冠层写
    # 死表只是遥感结构推断（体系红线 1：冠层单独
    # 定级 BA ≤0.62；R5 Z7：高带只定林型）——不得
    # 落终局判级面：冠层记录不进图面，照常由
    # build_survey_items 从 canopy_records 转实勘
    # 项（候选＋实勘，不定级）。sprint 帧维持现状
    # 落图，但日志明示低置信（公园多源互证、冠层
    # 表承重小）。OSM 植被面不走冠层表、不在此列。
    try:
        if _lb_grid is None and canopy_draw:
            if style == "forest":
                print(f"  综合：无低带覆盖（forest "
                      f"帧）——冠层定级面 "
                      f"{len(canopy_draw)} 个不落终局图"
                      f"面、转实勘项（T-9 从严：冠层表"
                      f"只作候选，判级低置信）")
                canopy_draw = []
            else:
                print(f"  综合：无低带覆盖（sprint "
                      f"帧）——冠层定级面 "
                      f"{len(canopy_draw)} 个按现状落图"
                      f"，判级为低置信推断（T-9 披露）")
    except Exception as _t9e:
        print(f"  综合：无低带口径处理跳过（{_t9e}）")

    # r105 植被五法实验钩子（ORIMAP_VEG_EXP=V1/V2/V3；未设或
    # V4/V5 时此处不动——V4 在综合调用点读 ORIMAP_V4_* 参数、
    # V5 在落图前换色板，见各处注记）。变体失败不许静默回退
    # 基线充数：异常直接抛出、整渲作废（实验完整性优先）。
    _vexp_mode = os.environ.get("ORIMAP_VEG_EXP", "")
    if _vexp_mode in ("V1", "V2", "V3"):
        import veg_exp_r105 as _vexp
        _pu105 = _path_u if "_path_u" in dir() else None
        _bs105 = _belt_st if "_belt_st" in dir() else {}
        _cs105 = _clu_st if "_clu_st" in dir() else {}
        if _vexp_mode == "V1":
            areas, canopy_draw = _vexp.apply_v1(
                areas, canopy_draw, _lb_grid, _bs105, _cs105,
                buildings, _pu105)
        elif _vexp_mode == "V2":
            if _ortho is None or not getattr(_ortho, "ok", False):
                raise SystemExit(
                    "r105-V2 需要正射影像，本帧影像不可用，整渲作废")
            areas, canopy_draw = _vexp.apply_v2(
                areas, canopy_draw, _lb_grid, _ortho, proj,
                _bs105, _cs105, buildings, _pu105)
        else:
            areas, canopy_draw, points, _v3_st = _vexp.apply_v3(
                areas, canopy_draw, _lb_grid, _bs105, _cs105,
                _cov_tree_xy if "_cov_tree_xy" in dir() else [],
                points)

    # 林分内镶嵌分裂（r109）：终局几何上按 SH15 场把
    # 自然林地大面内部按证据分带落级（细化则：内部差
    # 异化只许增、不整面降级）。置于全部整面判级工序
    # 之后、质地通道之前——下游再无整面判级可将其糊
    # 回整片（同终局拆簇的最终几何纪律）。仅公园语境。
    try:
        if not _wild and "_lb_grid" in dir() \
                and _lb_grid is not None \
                and "_lbv_field" in dir() \
                and os.environ.get(
                    "ORIMAP_R109_MOSAIC", "1") != "0":
            from scipy import ndimage as _ndi_m
            _sh15_1m = _ndi_m.uniform_filter(
                (_lb_grid.band_c3 > 0.28).astype(float),
                size=15, mode="nearest")
            _fv_m, _fx0_m, _fy0_m, _fcs_m = _lbv_field
            _nr_m, _nc_m = _fv_m.shape
            _cxs = _fx0_m + (np.arange(_nc_m) + 0.5) \
                * _fcs_m
            _cys = _fy0_m + (np.arange(_nr_m) + 0.5) \
                * _fcs_m
            _gx_m, _gy_m = np.meshgrid(_cxs, _cys)
            _ge_m, _gn_m = _lb_grid.to_en(
                _gx_m.ravel(), _gy_m.ravel())
            _gj_m = np.clip(
                (_ge_m + _lb_grid.g_half).astype(int),
                0, _sh15_1m.shape[1] - 1)
            _gi_m = np.clip(
                (_lb_grid.g_half - _gn_m).astype(int),
                0, _sh15_1m.shape[0] - 1)
            _sh15_sv = _sh15_1m[_gi_m, _gj_m].reshape(
                _fv_m.shape)
            _fp15_cache = {}

            def _field_poly15(thr, _sv=_sh15_sv,
                              _x0=_fx0_m, _y0=_fy0_m,
                              _cs=_fcs_m):
                if thr in _fp15_cache:
                    return _fp15_cache[thr]
                _sel = _sv > thr
                if not _sel.any():
                    _fp15_cache[thr] = None
                    return None
                _boxes = []
                for _rr in range(_sel.shape[0]):
                    _row = _sel[_rr]
                    _cc2 = 0
                    while _cc2 < _row.shape[0]:
                        if _row[_cc2]:
                            _c0 = _cc2
                            while _cc2 < _row.shape[0] \
                                    and _row[_cc2]:
                                _cc2 += 1
                            _boxes.append(box(
                                _x0 + _c0 * _cs,
                                _y0 + _rr * _cs,
                                _x0 + _cc2 * _cs,
                                _y0 + (_rr + 1) * _cs))
                        else:
                            _cc2 += 1
                from shapely.ops import \
                    unary_union as _uu_m
                _u = _uu_m(_boxes)
                _fp15_cache[thr] = _u
                return _u

            from shapely.ops import \
                unary_union as _uu_m2
            _ident_pm = []
            for _stx in (
                    _belt_st if "_belt_st" in dir()
                    else {},
                    _clu_st if "_clu_st" in dir()
                    else {}):
                _dm = (_stx or {}).get("domain")
                if _dm is not None and not _dm.is_empty:
                    _ident_pm.append(_dm)
            _ident_m = _uu_m2(_ident_pm) \
                if _ident_pm else None
            from shapely.geometry import \
                Point as _Pt_m
            _prot_m = [
                _Pt_m(-99.0, 24.0).buffer(20.0),
                _Pt_m(-258.0, -65.0).buffer(18.0)]
            _prot_m += [
                _Pt_m(_qx, _qy).buffer(15.0)
                for _qx, _qy in (
                    (-73.0, 48.0), (-246.0, 46.0),
                    (-263.0, -85.0), (-149.0, -145.0),
                    (-58.0, -201.0))]
            _prot_um = _uu_m2(_prot_m)
            # 陡坡合成门采样器（r109）：面均坡由
            # DTM 3 m 坡度栅格在面内 3 m  lattice
            # 上采样（帧坐标 contains 判定）。
            import lidar_lowband as _lbm_ms
            from shapely import contains_xy as _cxy_ms
            _sl3_ms = _lbm_ms._slope3_grid(_lb_grid)
            _d3_ms = _lb_grid.d_half
            _s3_ms = _lb_grid.d_step

            def _slope_sv(_poly):
                try:
                    _bx = _poly.bounds
                    _xs = np.arange(
                        _bx[0], _bx[2] + 1e-9, 3.0)
                    _ys = np.arange(
                        _bx[1], _bx[3] + 1e-9, 3.0)
                    if len(_xs) < 2 or len(_ys) < 2:
                        return None
                    _gx, _gy = np.meshgrid(_xs, _ys)
                    _fx = _gx.ravel()
                    _fy = _gy.ravel()
                    _in = _cxy_ms(_poly, _fx, _fy)
                    if _in.sum() < 4:
                        return None
                    _fe, _fn = _lb_grid.to_en(
                        _fx[_in], _fy[_in])
                    _gj = ((_fe + _d3_ms)
                           / _s3_ms).astype(int)
                    _gi = ((_d3_ms - _fn)
                           / _s3_ms).astype(int)
                    _ok = (_gi >= 0) & (_gj >= 0) \
                        & (_gi < _sl3_ms.shape[0]) \
                        & (_gj < _sl3_ms.shape[1])
                    if _ok.sum() < 4:
                        return None
                    _vv = _sl3_ms[_gi[_ok], _gj[_ok]]
                    _vv = _vv[np.isfinite(_vv)]
                    if len(_vv) < 4:
                        return None
                    return float(np.mean(_vv))
                except Exception:
                    return None

            areas, _ms_st = _gen.stand_mosaic_split(
                areas, _field_poly15,
                exempt_u=_ident_m, protect_u=_prot_um,
                slope_at=_slope_sv)
            canopy_draw, _ms_st2 = \
                _gen.stand_mosaic_split(
                    canopy_draw, _field_poly15,
                    exempt_u=_ident_m,
                    protect_u=_prot_um,
                    slope_at=_slope_sv)
            _ms_n = _ms_st["split"] + _ms_st2["split"]
            if _ms_n or _ms_st["exempt"] \
                    or _ms_st2["exempt"]:
                print(f"  综合：林分镶嵌分裂 "
                      f"{_ms_n} 面（areas "
                      f"{_ms_st['split']}＋冠层 "
                      f"{_ms_st2['split']}），身份豁免 "
                      f"{_ms_st['exempt'] + _ms_st2['exempt']}"
                      f" 面、探针/裁决护栏 "
                      f"{_ms_st['protected'] + _ms_st2['protected']}"
                      f" 面（SH15 场内分带，r109 细化则）")
                for _mx2, _my2, _ma2, _mk2, _mn2 in \
                        _ms_st["list"] + _ms_st2["list"]:
                    print(f"    [mosaic] "
                          f"({_mx2:+.0f},{_my2:+.0f}) "
                          f"{_mk2} {_ma2:.0f} m² → "
                          f"{_mn2} 片")
    except Exception as _mse:
        print(f"  综合：林分镶嵌分裂跳过（{_mse}）")

    # 坡度合成扩域（r111 F2，B-08）：r121 起默认关闭。
    # 其所实现的 2026-11-20「陡坡植被面按坡度加深等级」已于
    # 2026-11-21 被 Lijian 废止（执行规则表为准：定级只估植被
    # 单独造成的减速，坡度只触发核查，深绿须有植被减速证据）。
    # r120 实测它加深 31 面 / 12,720 m²，是南窗 410 超成图约
    # 3 倍的主因之一。环境变量 ORIMAP_R111_F2=1 可显式重开
    # （A/B 复现用），默认 0。
    try:
        if os.environ.get("ORIMAP_R111_F2", "0") != "0" \
                and "_slope_sv" in dir() \
                and "_lb_grid" in dir() \
                and _lb_grid is not None:
            import veg_exp_r105 as _vxF2
            _identF2 = _vxF2._identity_union(
                _belt_st if "_belt_st" in dir()
                else {},
                _clu_st if "_clu_st" in dir() else {})
            _protF2 = list(
                _protect_pts) if "_protect_pts" in dir() \
                else []
            _protF2 += [_Pt108(-99.0, 24.0),
                        _Pt108(-258.0, -65.0)]
            areas, _f2_st = _gen.slope_composition(
                areas, _slope_sv, ident_u=_identF2,
                protect_pts=_protF2)
            canopy_draw, _f2_st2 = \
                _gen.slope_composition(
                    canopy_draw, _slope_sv,
                    ident_u=_identF2,
                    protect_pts=_protF2)
            _f2_n = _f2_st["up"] + _f2_st2["up"]
            if _f2_n:
                print(f"  综合：坡度合成扩域 加深 "
                      f"{_f2_n} 面（areas "
                      f"{_f2_st['up']}＋冠层 "
                      f"{_f2_st2['up']}，两级 "
                      f"{_f2_st['up2'] + _f2_st2['up2']}），"
                      f"面积 "
                      f"{_f2_st['area'] + _f2_st2['area']:.0f}"
                      f" m²（r111 F2/B-08）")
                for _fx2 in _f2_st["list"] \
                        + _f2_st2["list"]:
                    print(f"    [slope+] "
                          f"({_fx2[0]:+.0f},"
                          f"{_fx2[1]:+.0f}) "
                          f"{_fx2[2]}→{_fx2[3]} "
                          f"{_fx2[4]} m² 坡 {_fx2[5]}")
    except Exception as _f2e:
        print(f"  综合：坡度合成扩域跳过（{_f2e}）")

    # 面内镶嵌剖分（r121，ITEM A）：大植被面按低+中带占用
    # 的面内双峰剖分（generalisation.split_face_mosaic）。
    # 在坡度合成位之后、深级证据门之前：剖出的净部（park/
    # forest）不再是深级面，证据门随后复核密部。
    if os.environ.get("ORIMAP_MOSAIC_SPLIT", "1") != "0":
        try:
            import veg_exp_r105 as _vxMS
            _identMS = _vxMS._identity_union(
                _belt_st if "_belt_st" in dir() else {},
                _clu_st if "_clu_st" in dir() else {})
            _protMS = list(
                _protect_pts) if "_protect_pts" in dir() else []
            _protMS += [_Pt108(-99.0, 24.0),
                        _Pt108(-258.0, -65.0)]
            areas, _ms_st = _gen.split_face_mosaic(
                areas, _lb_grid if "_lb_grid" in dir() else None,
                ident_u=_identMS, protect_pts=_protMS)
            if _ms_st.get("split") or _ms_st.get("regrade"):
                print(f"  综合：面内镶嵌剖分 剖分 "
                      f"{_ms_st['split']} 面、整面重定级 "
                      f"{_ms_st['regrade']} 面（净部 "
                      f"{_ms_st['area_clean']:.0f} m²、密部 "
                      f"{_ms_st['area_dense']:.0f} m²）")
                for _mx in _ms_st["list"][:12]:
                    print(f"    [mosaic-split] "
                          f"({_mx[0]:+.0f},{_mx[1]:+.0f}) "
                          f"{_mx[2]}→{_mx[3]} {_mx[4]:.0f} m²")
        except Exception as _mse:
            print(f"  综合：面内镶嵌剖分跳过（{_mse}）")

    # 深级证据门（r114-B，执行规则表 B-06/07/08）：全部
    # 判级通道（坡度合成/崖下下限/带下限/伴生推定）之后
    # 逐面复核深级（408/410）自身足迹的低+中带证据；
    # 地面采样充分而林下近空者封顶 406。身份域与 L4
    # 裁决/探针宿主面豁免（同 slope_composition 口径，
    # 裁决点另加 q6–q9 实勘点：带日期的现场记录定标
    # 签）。env ORIMAP_R114B_EVGATE=0 关。
    if os.environ.get("ORIMAP_R114B_EVGATE", "1") != "0":
        try:
            if "_lb_grid" in dir() and _lb_grid is not None:
                import veg_exp_r105 as _vxEV
                _identEV = _vxEV._identity_union(
                    _belt_st if "_belt_st" in dir() else {},
                    _clu_st if "_clu_st" in dir() else {})
                _protEV = list(
                    _protect_pts) if "_protect_pts" in dir() \
                    else []
                _protEV += [_Pt108(-99.0, 24.0),
                            _Pt108(-258.0, -65.0),
                            _Pt108(-73.0, 48.0),
                            _Pt108(-246.0, 46.0),
                            _Pt108(-263.0, -85.0),
                            _Pt108(-149.0, -145.0)]
                areas, _ev_st = _gen.deep_grade_evidence_gate(
                    areas, _lb_grid, ident_u=_identEV,
                    protect_pts=_protEV)
                canopy_draw, _ev_st2 = \
                    _gen.deep_grade_evidence_gate(
                        canopy_draw, _lb_grid,
                        ident_u=_identEV, protect_pts=_protEV)
                if _ev_st.get("no_mid") or _ev_st2.get(
                        "no_mid"):
                    print("  综合：深级证据门未开火——点云格"
                          "无中带数组（旧 npz），深级无低+中"
                          "带复核（r114-B，如实声明）")
                _ev_n = _ev_st["capped"] + _ev_st2["capped"]
                if _ev_n:
                    print(f"  综合：深级证据门 封顶 "
                          f"{_ev_n} 面"
                          f"（{_ev_st['area'] + _ev_st2['area']:.0f}"
                          f" m²，地面采样充分而低+中带近空，"
                          f"深绿无林下证据→406，r114-B）")
                    for _ex in _ev_st["list"] \
                            + _ev_st2["list"]:
                        print(f"    [evgate] "
                              f"({_ex[0]:+d},{_ex[1]:+d}) "
                              f"{_ex[2]}→{_ex[3]} "
                              f"{_ex[4]} m² lm={_ex[5]} "
                              f"gnd={_ex[6]}/m²")
                _gov.PROCS.set(
                    "deep_grade_evidence_gate",
                    "degraded" if (_ev_st.get("no_mid")
                                   or _ev_st2.get("no_mid"))
                    else ("changed" if _ev_n else "nochange"),
                    f"封顶 {_ev_n} 面"
                    + ("；点云格无中带数组，深级未经低+中带复核"
                       "（如实声明）"
                       if (_ev_st.get("no_mid")
                           or _ev_st2.get("no_mid")) else ""))
        except Exception as _eve:
            print(f"  综合：深级证据门跳过（{_eve}）")
            _gov.PROCS.set("deep_grade_evidence_gate",
                           "failed", str(_eve))

    # 带缘林片并入（r114-B）：带域贴边 forest 缘条并入带
    # 体，消除带南缘白色齿列（作用域/判据见
    # generalisation.belt_fringe_absorb）。须在终局自然
    # 化之前（并入后带面轮廓统一平滑）。env
    # ORIMAP_R114B_FRINGE=0 关。
    if os.environ.get("ORIMAP_R114B_FRINGE", "1") != "0":
        try:
            _belt_dom = (_belt_st or {}).get("domain") \
                if "_belt_st" in dir() else None
            if _belt_dom is not None:
                areas, _fr_st = _gen.belt_fringe_absorb(
                    areas, _belt_dom)
                canopy_draw, _fr_st2 = \
                    _gen.belt_fringe_absorb(canopy_draw,
                                            _belt_dom)
                _fr_n = _fr_st["absorbed"] \
                    + _fr_st2["absorbed"]
                if _fr_n:
                    print(f"  综合：带缘林片并入 {_fr_n} 片"
                          f"（{_fr_st['area'] + _fr_st2['area']:.0f}"
                          f" m² 缘条并入带体、齿列消除，"
                          f"r114-B）")
                    for _fx in _fr_st["list"] \
                            + _fr_st2["list"]:
                        print(f"    [fringe] "
                              f"({_fx[0]:+d},{_fx[1]:+d}) "
                              f"{_fx[2]} m²")
        except Exception as _fre:
            print(f"  综合：带缘林片并入跳过（{_fre}）")

    # 终局自然化再执行（r114-B，条纹三段诊断定点）：植被
    # 自然化平滑（11404–11413）跑在身份层之前——整带认定
    # （unify_green_belts 11521）/床簇/终局拆片/镶嵌分裂
    # 在其后重建或改形植被面，新阶梯边无人再管（南带主
    # 面终渲直角占比 0.198、带南缘 2.4 m 量化台阶成齿列
    # 实证）。按 B-15「终局几何上再执行一遍」的同源纪
    # 律，在质地之前对植被面集再跑一遍自然化（栅格签名
    # 门自带过滤：已自然化的面不重复动）。env
    # ORIMAP_R114B_NAT=0 关。
    if os.environ.get("ORIMAP_R114B_NAT", "1") != "0":
        try:
            areas, _nat_n = _gen.smooth_raster_veg_faces(
                areas)
            canopy_draw, _nat_n2 = \
                _gen.smooth_raster_veg_faces(canopy_draw)
            if _nat_n or _nat_n2:
                print(f"  综合：终局自然化再执行 "
                      f"{_nat_n + _nat_n2} 面（身份层后重建"
                      f"面的阶梯边→自然曲线，r114-B）")
        except Exception as _nate:
            print(f"  综合：终局自然化再执行跳过（{_nate}）")

    # r107 质地通道＋紫格补画＋小色斑清理（r106 合并轮；
    # texture_r107 模块，默认开，env 可分别关停作 A/B）。
    # 失败不许静默回退基线充数：异常直接抛出、整渲作废
    # （与 r105 钩子同纪律）。
    import texture_r107 as _tex107
    _r112_stage_dump("pre_tex", areas, canopy_draw)
    _gov.TRACE.snapshot("pre_tex", areas, canopy_draw)
    if os.environ.get("ORIMAP_R112_DUMP"):
        try:
            import pickle as _pk112d
            _doms = {}
            for _nm112, _st112 in (
                    ("belt", _belt_st if "_belt_st" in dir()
                     else {}),
                    ("clu", _clu_st if "_clu_st" in dir()
                     else {})):
                _dm112 = (_st112 or {}).get("domain")
                _doms[_nm112] = _dm112.wkb_hex \
                    if _dm112 is not None else None
                _md112 = (_st112 or {}).get("member_domain")
                _doms[_nm112 + "_member"] = \
                    _md112.wkb_hex if _md112 is not None \
                    else None
            with open(os.environ["ORIMAP_R112_DUMP"]
                      + "_domains.pkl", "wb") as _f112:
                _pk112d.dump(_doms, _f112)
        except Exception:
            pass
    areas, canopy_draw, points, _tex_st = _tex107.apply_all(
        areas, canopy_draw, points,
        _lb_grid if "_lb_grid" in dir() else None,
        _belt_st if "_belt_st" in dir() else {},
        _clu_st if "_clu_st" in dir() else {},
        _cov_tree_xy if "_cov_tree_xy" in dir() else [],
        buildings,
        _path_u if "_path_u" in dir() else None,
        contour_pack, proj, style, half_w, half_h,
        park_body_u=(org_meta.get("park_body")
                     if org_meta else None),
        park_nbr_u=(org_meta.get("park_neighbours")
                    if org_meta else None),
        golf_u=(org_meta.get("golf_u")
                if org_meta else None),
        turf_lock_u=(_turf_lock_u
                     if "_turf_lock_u" in dir() else None))
    # 草坪硬锁·扫尾已撤（r121 修正二）：同先溶——用已退
    # 地面几何二次审判 park_open_ground 已判过的冠层
    # 记录，误撤真灌木斑块。锁的面级执法只在
    # park_open_ground 内（旁路）；质地侧只滤点。
    _gov.PROCS.set("texture_r107", "changed",
                   f"质地通道统计 {len(_tex_st or {})} 项")
    # r114-A 硬面优先：植被判级面不压盖已观测硬表面
    # （铺装/水面/建筑）——观测几何优先于推断几何（模型库
    # 总纲「保护关系」/C-05）。env ORIMAP_R114A_HARDCUT=0 关。
    if os.environ.get("ORIMAP_R114A_HARDCUT", "1") != "0":
        try:
            from shapely.ops import unary_union as _uu_hc
            _hard_ps = [p for k, p in areas
                        if k in ("paved", "water", "roof")
                        and p is not None and not p.is_empty]
            _hard_ps += [b for b in buildings
                         if b is not None and not b.is_empty]
            _hc_n = 0
            if _hard_ps:
                _hard_u = _uu_hc(_hard_ps)
                areas, _hc_st = _gen.hard_surface_veg_cut(
                    areas, _hard_u)
                canopy_draw, _hc_st2 = \
                    _gen.hard_surface_veg_cut(canopy_draw, _hard_u)
                _hc_n = _hc_st["cut_faces"] + _hc_st2["cut_faces"]
                if _hc_n:
                    print(f"  综合：硬面优先切割 {_hc_n} 面、"
                          f"切除 "
                          f"{_hc_st['cut_area'] + _hc_st2['cut_area']:.0f}"
                          f" m²（整面被切除 "
                          f"{_hc_st['gone'] + _hc_st2['gone']}，"
                          f"r114-A）")
                    for _hx in _hc_st["list"] + _hc_st2["list"]:
                        print(f"    [hardcut] ({_hx[0]:+d},"
                              f"{_hx[1]:+d}) {_hx[2]} {_hx[3]}"
                              f" m² 交叠 {_hx[4]}")
                _gov.PROCS.set(
                    "hard_surface_veg_cut",
                    "changed" if _hc_n else "nochange",
                    f"切割 {_hc_n} 面")
        except Exception as _hce:
            print(f"  综合：硬面优先切割跳过（{_hce}）")
            _gov.PROCS.set("hard_surface_veg_cut", "failed",
                           str(_hce))
    else:
        _gov.PROCS.set("hard_surface_veg_cut", "off",
                       "env ORIMAP_R114A_HARDCUT=0")
    _r112_stage_dump("post_tex", areas, canopy_draw)
    _gov.TRACE.snapshot("post_tex", areas, canopy_draw)
    if os.environ.get("ORIMAP_TEX_DUMP"):
        try:
            import json as _json_td
            Path(os.environ["ORIMAP_TEX_DUMP"]).write_text(
                _json_td.dumps(_tex_st, ensure_ascii=False,
                               default=str), encoding="utf-8")
        except Exception:
            pass

    # 护栏①路廊末端防御（r117；v6.56 治理 G2 化＋紫床
    # 修复）：全部身份/定级工序之后、绘图之前，植被判级
    # 面与身份地面让出车行路廊。工序声明、变更记录与
    # 回归断言见 _road_corridor_defence 函数头注。掩膜
    # 默认仅车行路廊缓冲（road）；env
    # ORIMAP_R117_ROADCUT_MASK=legacy 复现 r117–r119 旧
    # 口径（铺装并集∪路廊）供行为保持回放。
    # env ORIMAP_R117_ROADCUT=0 关。
    if os.environ.get("ORIMAP_R117_ROADCUT", "1") != "0":
        try:
            areas, canopy_draw, _rc_st = \
                _road_corridor_defence(areas, canopy_draw,
                                       road_plans)
            _gov.TRACE.snapshot("post_roadcut", areas,
                                canopy_draw)
            if _rc_st["n"]:
                print(f"  综合：护栏①路廊末端防御 "
                      f"{_rc_st['n']} 面让出车行路廊 "
                      f"{_rc_st['total']:.0f} m²（身份工序"
                      f"之后、绘图之前，掩膜="
                      f"{_rc_st['mask_mode']}，r117/v6.56）")
            for _alm in _rc_st["assert_alarms"]:
                print(f"  综合：⚠ 路廊防御回归断言：{_alm}"
                      f"——身份地面损失未被路廊解释（治理 "
                      f"G2）")
            _gov.PROCS.set(
                "road_corridor_defence",
                "changed" if _rc_st["n"] else "nochange",
                f"掩膜={_rc_st['mask_mode']}；切 {_rc_st['n']}"
                f" 面 {_rc_st['total']:.0f} m²（冠层另 "
                f"{_rc_st['canopy_n']} 面 "
                f"{_rc_st['canopy_total']:.0f} m²）；身份地面"
                f"损失 {_rc_st['identity_lost']:.0f} m²；变更"
                f"记录已入 governance-changes.json")
        except Exception as _rce:
            print(f"  综合：⚠ 路廊末端防御跳过（{_rce}）")
            _gov.PROCS.set("road_corridor_defence", "failed",
                           str(_rce))
    else:
        _gov.PROCS.set("road_corridor_defence", "off",
                       "env ORIMAP_R117_ROADCUT=0")

    # 园内路切开（r121 G4）：路廊防御之后、绘图之前。
    if os.environ.get("ORIMAP_GARDEN_PATHCUT", "1") != "0":
        try:
            areas, _gp_st = _garden_path_cut(areas, road_plans)
            if _gp_st["n"]:
                print(f"  综合：园内路切开 {_gp_st['n']} 面、"
                      f"露出 {_gp_st['total']:.0f} m²（r121 G4）")
            _gov.PROCS.set(
                "garden_path_cut",
                "changed" if _gp_st["n"] else "nochange",
                f"切 {_gp_st['n']} 面 "
                f"{_gp_st['total']:.0f} m²")
        except Exception as _gpe:
            print(f"  综合：⚠ 园内路切开跳过（{_gpe}）")
            _gov.PROCS.set("garden_path_cut", "failed", str(_gpe))

    # r121 C2：平台边线短段过滤（<5.6 m 的残段不画——T 口径
    # 最小成图长度；r120 山顶窗 16 段中有 1 段 0.4 m 残段）。
    # 长台地环本身按 T 口径保留（环的泛化/合并是独立项）。
    try:
        from shapely.geometry import LineString as _LS_f
        _pe0 = list(platform_edges or [])
        platform_edges = [
            _cs for _cs in _pe0
            if len(_cs) >= 2
            and _LS_f(_cs).length >= 5.6]
        if len(platform_edges) != len(_pe0):
            print(f"  综合：平台边线短段过滤 "
                  f"{len(_pe0)} → {len(platform_edges)} 段")
    except Exception:
        pass

    if os.environ.get("ORIMAP_DEBUG_FACES"):
        try:
            import json as _json_dbg
            _dbg = {
                "areas": [
                    {"k": _k, "a": round(_p.area, 1),
                     "c": [round(_p.centroid.x, 1),
                           round(_p.centroid.y, 1)],
                     "b": [round(v, 1) for v in _p.bounds]}
                    for _k, _p in areas],
                "canopy": [
                    {"k": _k, "a": round(_p.area, 1),
                     "c": [round(_p.centroid.x, 1),
                           round(_p.centroid.y, 1)],
                     "b": [round(v, 1) for v in _p.bounds]}
                    for _k, _p in canopy_draw]}
            # 探针：关键点位的覆盖面栈（底→顶），
            # 定位「点上有面却画错色」类问题
            try:
                from shapely.geometry import \
                    Point as _Pt_dbg
                _probes = {
                    "q6": (-73.0, 48.0),
                    "q7": (-246.0, 46.0),
                    "q8": (-263.0, -85.0),
                    "q9": (-149.0, -145.0),
                    "q10": (-58.0, -201.0),
                    "bandA": (-55.0, 55.0),
                    "patchC": (-57.0, 152.0),
                    "grove": (163.0, 101.0),
                    "strip1": (62.0, 88.0),
                    "strip2": (45.0, 55.0),
                    "strip3": (35.0, 115.0)}
                _dbg["probes"] = {}
                for _pn, (_px, _py) in _probes.items():
                    _pt = _Pt_dbg(_px, _py)
                    _stk = [[_k, round(_p.area, 1)]
                            for _k, _p in areas
                            if _p.contains(_pt)]
                    _stk.sort(key=lambda _s: -_s[1])
                    _cst = [[_k, round(_p.area, 1)]
                            for _k, _p in canopy_draw
                            if _p.contains(_pt)]
                    _cst.sort(key=lambda _s: -_s[1])
                    _dbg["probes"][_pn] = {
                        "areas_bottom_to_top": _stk,
                        "canopy_bottom_to_top": _cst}
            except Exception:
                pass
            with open(os.path.join(args.out,
                                   "debug-faces.json"),
                      "w") as _fh:
                _json_dbg.dump(_dbg, _fh)
            print("  调试：面清单已导出 debug-faces.json")
            if os.environ.get("ORIMAP_DEBUG_WKT"):
                with open(os.path.join(
                        args.out, "debug-faces-wkt.txt"),
                        "w") as _fh:
                    for _k, _p in areas:
                        _fh.write(f"A\t{_k}\t"
                                  f"{_p.area:.1f}\t"
                                  f"{_p.wkt}\n")
                    for _k, _p in canopy_draw:
                        _fh.write(f"C\t{_k}\t"
                                  f"{_p.area:.1f}\t"
                                  f"{_p.wkt}\n")
                print("  调试：面几何已导出 "
                      "debug-faces-wkt.txt")
                try:
                    from shapely.geometry import \
                        LineString as _LS_dbg
                    with open(os.path.join(
                            args.out, "debug-lines.txt"),
                            "w") as _lf:
                        for _nm, _lst in (
                                ("bank", bank_lines),
                                ("platform_edge",
                                 platform_edges)):
                            for _cs in _lst or []:
                                if len(_cs) >= 2:
                                    _lf.write(
                                        f"{_nm}\t"
                                        f"{_LS_dbg(_cs).wkt}\n")
                except Exception:
                    pass
        except Exception as _de:
            print(f"  调试：面清单导出失败（{_de}）")

    # r106：成图实测色板已转正为 PALETTES 默认（原 r105-V5
    # 实验开关删除；过渡点网 confetti 实现不转正，已随本轮
    # 在 draw 处移除）。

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
             road_widths=road_widths, banks=bank_lines,
             road_plans=road_plans, landforms=landform_xy,
             body_only=args.body_only,
             labels=org_meta.get("labels", ()) if os.environ.get("ORIMAP_LABELS") else (),
             unidentified_rings=org_meta.get("unidentified_rings", ()),
             forbidden_roads=forbidden_roads,
             platform_edges=platform_edges)

    # 核勘清单 + 地图级质检（v6.19，与综合阶段配套）：只记录、
    # 只报告，不改变图面、不拦截出图。底图与带路线任务都产出。
    try:
        _date = time.strftime("%Y-%m-%d")
        # 核勘清单的道路项（v6.37）：明显程度未知的小径链
        # （按链合并，带机器预判）——「疑似路径」符号级退
        # 役，未核实存在性只产生清单项、不产生符号。
        _road_items = _gen.build_road_survey_items(
            road_records, roads, proj)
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
        # 推断紫区核对（v6.36）：短距离图上每一块住宅紫逐块
        # 入清单——推断面（建筑密度）与 OSM 直标面分开标注
        # 来源（紫区核对准则：紫是推断不是事实，实勘确认
        # 可进入即取消紫）。林地式样住宅面非紫，走既有项。
        _purple = []
        if style == "sprint":
            _inf_ids = {id(_sp) for _sp in _res_faces}
            for _sp in _res_faces:
                _purple.append((_sp, "建筑密度推断住宅地"))
            # 直标紫同规入册（v6.39 §六，BCCH 漏洞）：OSM 直
            # 标住宅面必须逐块进核对清单、来源可区分。旧版
            # 虽已传参，但整块多边形只按其质心立一项——BCCH
            # 东南大块的母多边形质心在别处，该块实得 0 项。
            # 现按子多边形拆分并裁到图框：框内每一块直标紫
            # 都在自身位置立项，框外部分不立虚项。
            try:
                from shapely.geometry import box as _pbox
                _pframe = _pbox(-half_w, -half_h, half_w, half_h)
            except Exception:
                _pframe = None
            for (_k, _p) in areas:
                if _k == "residential" and id(_p) not in _inf_ids:
                    _subs = list(_p.geoms) \
                        if isinstance(_p, MultiPolygon) else [_p]
                    for _sub in _subs:
                        _entry = _sub
                        if _pframe is not None:
                            try:
                                _entry = _sub.intersection(_pframe)
                            except Exception:
                                _entry = _sub
                        if _entry is not None \
                                and not _entry.is_empty \
                                and _entry.area > 0:
                            _purple.append(
                                (_entry, "OSM 直标住宅面"))
            # 碎片取消转入册（v6.39 §六）：build_survey_items
            # 已支持「碎片取消」来源分支（grade 明示未落图、
            # 不谎称已涂紫），故正式传入 purple_faces 立项。
            if _purple_cancelled:
                for (_cp, _ca) in _purple_cancelled:
                    _purple.append(
                        (_cp, "推断紫碎片取消（高密区最小片幅）"))
                print(f"  核勘接线：紫碎片取消 "
                      f"{len(_purple_cancelled)} 片已传入 "
                      "purple_faces 立「碎片取消」核对项")
        # 大面积存疑面立项接线（v6.39 §五/§十）：施工面
        # （construction 类，≥200 m²）与湿地/marsh 面
        # （≥2000 m²）整面存疑、桌面不可判，必须有项——
        # 参数格式按 generalisation.build_survey_items 现行
        # 签名（已落地：wetland_faces=(poly, area_m2, 来源)、
        # construction_faces=(poly, area_m2)）；签名若在集
        # 成时变动，以 inspect 守卫、缺参时只日志计数不崩。
        _wet_faces = []
        _con_faces = []
        for _k, _p in areas:
            if _k == "marsh" and _p.area >= 2000:
                _subs = list(_p.geoms) \
                    if isinstance(_p, MultiPolygon) else [_p]
                for _sub in _subs:
                    if _sub.area >= 2000:
                        _wet_faces.append(
                            (_sub, round(_sub.area),
                             "OSM natural=wetland/marsh 面"))
            elif _k == "construction" and _p.area >= 200:
                _subs = list(_p.geoms) \
                    if isinstance(_p, MultiPolygon) else [_p]
                for _sub in _subs:
                    if _sub.area >= 200:
                        _con_faces.append(
                            (_sub, round(_sub.area)))
        if _wet_faces or _con_faces:
            print(f"  核勘接线：大面存疑立项——湿地 "
                  f"{len(_wet_faces)} 面（≥2000 m²）、施工 "
                  f"{len(_con_faces)} 面（≥200 m²）")
        import inspect as _inspect
        _bs_params = _inspect.signature(
            _gen.build_survey_items).parameters
        _extra_kw = {}
        if "wetland_faces" in _bs_params:
            _extra_kw["wetland_faces"] = _wet_faces
        elif _wet_faces:
            print("  核勘接线：wetland_faces 参数未落地，"
                  "湿地大面仅日志计数，待对齐")
        if "construction_faces" in _bs_params:
            _extra_kw["construction_faces"] = _con_faces
        elif _con_faces:
            print("  核勘接线：construction_faces 参数未落地，"
                  "施工大面仅日志计数，待对齐")
        _s_items, _s_agg = _gen.build_survey_items(
            canopy_records, landform_xy,
            derived_builtup, proj, rock_candidates=rock_cands,
            suspect_areas=_suspects, purple_faces=_purple,
            bank_candidates=bank_cands, road_items=_road_items,
            veg_extra_items=_veg_extra_items,
            bench_candidates=bench_cands, **_extra_kw)
        # 短唇段实勘项汇入（审计 P-2：台面阶段收集的
        # <2.4 m 唇段在此统一入册，不静默丢弃）。
        for _sx, _sy, _sl in _short_lips:
            try:
                _slat, _slon = proj.inverse(_sx, _sy)
                _s_items.append({
                    "type": "短台地唇段（待实勘）",
                    "lat": round(_slat, 5),
                    "lon": round(_slon, 5),
                    "grade": "DTM 检出落差唇段但长度 "
                             "<2.4 m、采样不足，未落图",
                    "area_m2": 0,
                    "confidence": "low",
                    "priority": "普通",
                    "evidence": f"台面环唇段长 {_sl:.1f} m，"
                                f"2 m DTM 仅 1–2 采样"
                                f"（审计 P-2）"})
            except Exception:
                pass
        # 电力线走廊疑问项（v6.40，Camosun 复拆 §5）：成图
        # 亮绿清理带是实勘知识、OSM 无走廊面——只立项待
        # 核，不落图（数据上限销账口径）。
        if powerlines:
            _cor_n = 0
            for _pcs in powerlines:
                if _cor_n >= 6:
                    break
                if len(_pcs) < 2:
                    continue
                try:
                    _cl = LineString(_pcs)
                except Exception:
                    continue
                if _cl.length < 100.0:
                    continue
                _cc = _cl.centroid
                _clat, _clon = proj.inverse(_cc.x, _cc.y)
                _s_items.append({
                    "type": "电力线走廊（清理带待核）",
                    "lat": round(_clat, 5), "lon": round(_clon, 5),
                    "grade": "图上仅画 510 线、未画清理带",
                    "area_m2": 0,
                    "confidence": "low", "priority": "中",
                    "evidence": "OSM 仅有 power=line 线要素，"
                                "无 cutline/走廊清理带面要素"
                                "（Camosun 复拆 §5）",
                    "reason": "GVOC 成图把电力线走廊画成亮绿"
                              "清理带（线状参照）——那是实勘"
                              "知识：请实勘确认走廊下清理宽度"
                              "与植被等级，确认后在编辑器按"
                              "406 级带补绘；未确认前图面只"
                              "保留刻度线",
                })
                _cor_n += 1
            if _cor_n:
                print(f"  核勘接线：电力线走廊疑问项 {_cor_n} 条"
                      "（清理带待核，只立项不落图，v6.40）")
        # 影像否决平面转实勘（v6.51）：DTM 判为建成平面但
        # 影像铺装度 <0.20——双源冲突，桌面不裁决，实勘确认
        # 地面材质后决定画铺装面还是恢复真实地表。
        for _dpoly, _dpf in _demoted_planes:
            _dc = _dpoly.representative_point()
            _dlat, _dlon = proj.inverse(_dc.x, _dc.y)
            _s_items.append({
                "type": "平面候选影像未证（待实勘）",
                "lat": round(_dlat, 5), "lon": round(_dlon, 5),
                "grade": "DTM 平坦面＋建成邻接曾判铺装平面，"
                         "影像未证，未绘制",
                "area_m2": round(_dpoly.area),
                "confidence": "low", "priority": "普通",
                "evidence": f"DTM 平面候选（面积 "
                            f"{_dpoly.area:.0f} m²），Esri 正射"
                            f"影像铺装度仅 {_dpf:.2f}（<0.20）"
                            f"——双源冲突",
                "reason": "请实勘确认地面材质：确为铺装则在"
                          "编辑器补绘铺装面；为草坪/裸土则维持"
                          "现状地表绘制",
            })
        if _demoted_planes:
            print(f"  核勘接线：影像否决平面立项 "
                  f"{len(_demoted_planes)} 条（v6.51）")
        # 影像提取平面内岛立项（v6.54）：岛已落图（影像
        # 证有），但材质（花坛/草坪/灌木）与边界是影像
        # 口径——实勘确认后定稿，误报可在编辑器删除。
        for _ipoly, _hint in _ortho_islands:
            _ic = _ipoly.representative_point()
            _ilat, _ilon = proj.inverse(_ic.x, _ic.y)
            _s_items.append({
                "type": "影像提取地物（待实勘）",
                "lat": round(_ilat, 5), "lon": round(_ilon, 5),
                "grade": "铺装平面内的非铺装岛，已按"
                         + ("草坪" if _hint == "park"
                            else "花坛") + "落图",
                "area_m2": round(_ipoly.area),
                "confidence": "low", "priority": "普通",
                "evidence": "Esri 正射影像在铺装面内检出"
                            "非铺装岛（植被/土色连通域），"
                            "OSM 无此地物；影像为秋季捕获，"
                            "边界含阴影不确定性（规范 §四）",
                "reason": "请实勘确认岛的材质与边界：花坛/"
                          "草坪/灌木丛属实则保留并修边；为"
                          "影子或铺装误报则在编辑器删除",
            })
        if _ortho_islands:
            print(f"  核勘接线：影像提取岛立项 "
                  f"{len(_ortho_islands)} 条（v6.54）")
        # 影像铺装斑块立项（修复批）：斑块已落图（影像
        # 证有），边界是影像口径且秋季影区可能漏检/误
        # 检——实勘确认材质与边界后定稿。
        for _ppoly in _ortho_patches:
            _pc2 = _ppoly.representative_point()
            _plat, _plon = proj.inverse(_pc2.x, _pc2.y)
            _s_items.append({
                "type": "影像提取地物（待实勘）",
                "lat": round(_plat, 5), "lon": round(_plon, 5),
                "grade": "路网旁铺装斑块（交汇面/加宽面类），"
                         "已按铺装面落图",
                "area_m2": round(_ppoly.area),
                "confidence": "low", "priority": "普通",
                "evidence": "Esri 正射影像在路网旁检出铺装"
                            "连通域，OSM 只有中心线、无此面；"
                            "影像为秋季捕获，树影区可能漏检邻近"
                            "硬表面（阴影保留口径，规范 §四）",
                "reason": "请实勘确认斑块的材质与边界：铺装"
                          "属实则保留并修边；为影子/裸土误报"
                          "则在编辑器删除",
            })
        if _ortho_patches:
            print(f"  核勘接线：影像铺装斑块立项 "
                  f"{len(_ortho_patches)} 条（修复批）")
        # 交汇口合成面立项（调整轮）：节点盘是路网几何
        # 推断，半径与形状为口径值——实勘核实铺开范围。
        for _apoly in _aprons:
            _ac = _apoly.representative_point()
            _alat, _alon = proj.inverse(_ac.x, _ac.y)
            _s_items.append({
                "type": "路网推断地物（待实勘）",
                "lat": round(_alat, 5), "lon": round(_alon, 5),
                "grade": "路径交汇口铺开面，已按节点盘合成"
                         "落图",
                "area_m2": round(_apoly.area),
                "confidence": "medium", "priority": "普通",
                "evidence": "OSM 路网 ≥3 条步行线共享节点，"
                            "交汇处按成图口径必有铺开面；"
                            "影像秋季片信号碎弱未能提取",
                "reason": "请实勘核实交汇口的实际铺开范围与"
                          "材质，属实则修边定稿，范围出入大"
                          "则在编辑器调整",
            })
        if _aprons:
            print(f"  核勘接线：交汇口合成面立项 "
                  f"{len(_aprons)} 条（调整轮）")
        # 路径尽头平盘立项（综合判断）：多源证据链推断
        # 的观景平台，边界为口径圆盘——实勘核实存在与
        # 实际形状后定稿，不存在则删。
        for _pad in _pads:
            _dc = _pad.representative_point()
            _dlat, _dlon = proj.inverse(_dc.x, _dc.y)
            _s_items.append({
                "type": "地形推断地物（待实勘）",
                "lat": round(_dlat, 5), "lon": round(_dlon, 5),
                "grade": "路径尽头平盘（观景平台类），已按"
                         "铺装圆盘落图",
                "area_m2": round(_pad.area),
                "confidence": "medium", "priority": "普通",
                "evidence": "步行线在此终止＋DTM 丘顶平盘"
                            "（人工整平肩部）＋成图先例在此"
                            "画铺开面；OSM 无面、影像秋季"
                            "树影覆盖，单一数据源皆无此地物",
                "reason": "请实勘核实平台是否存在及实际形"
                          "状：属实则按实形修边；不存在则"
                          "在编辑器删除",
            })
        if _pads:
            print(f"  核勘接线：路径尽头平盘立项 "
                  f"{len(_pads)} 条（综合判断）")
        # 林缘补白立项（综合判断）：低带＋冠层双判据从
        # 绿面切出的 405 白面——实勘核实林下是否真的空
        # 旷可跑，误判则在编辑器改回原级。
        for _fp in _fringe405:
            _fc = _fp.representative_point()
            _flat, _flon = proj.inverse(_fc.x, _fc.y)
            _s_items.append({
                "type": "植被判读地物（待实勘）",
                "lat": round(_flat, 5), "lon": round(_flon, 5),
                "grade": "林内空地补白 405（林下低占用），"
                         "已落图",
                "area_m2": round(_fp.area),
                "confidence": "medium", "priority": "普通",
                "evidence": "LiDAR 低带占用低（27 m 窗均值 "
                            "≤0.15），与成图画白林块的实测"
                            "特征一致（低带中位差约 5 倍）；"
                            "冠层不参与判定（r33 定案，审计 "
                            "P-3 更正旧口径）",
                "reason": "请实勘核实该处林下是否空旷可跑："
                          "属实保留 405；林下实际有灌木层则"
                          "在编辑器改回 406/408",
            })
        if _fringe405:
            print(f"  核勘接线：林缘补白立项 "
                  f"{len(_fringe405)} 条（综合判断）")
        # 推断台阶立项（v6.47）：过门落图者与未过门仅立项
        # 者都进清单——落图是 DTM 坡度推断、非实测，实勘
        # 确认台阶存在与级数后定稿。
        for _sruns, _drawn in ((_step_drawn, True),
                               (_step_weak, False)):
            for _ri, _pts, _len, _mx in _sruns:
                if len(_pts) < 2:
                    continue
                _cc = _pts[len(_pts) // 2]
                _slat, _slon = proj.inverse(*_cc)
                _s_items.append({
                    "type": "推断台阶（DTM 坡度）",
                    "lat": round(_slat, 5),
                    "lon": round(_slon, 5),
                    "grade": ("已按台阶符号绘制、待实勘确认"
                              if _drawn else
                              "未绘制（陡径候选），仅列入核勘清单"),
                    "area_m2": 0,
                    "confidence": "low" if not _drawn else "medium",
                    "priority": "普通",
                    "evidence": (f"HRDEM DTM 沿径坡度推断：陡段 "
                                 f"{_len:.0f} m、最大坡度 "
                                 f"{_mx * 100:.0f}%"
                                 + ("，且攀附陡坎（过门落图）"
                                    if _drawn else
                                    "，未贴陡坎（未过落图门）")),
                    "reason": "OSM 该段仅标 footway/path、无 "
                              "steps 标注；坡度形态符合人工台"
                              "阶，请实勘确认是否为台阶及大致"
                              "级数，确认后定稿",
                    "predicted": "台阶",
                    "predict_basis": "DTM 沿径坡度 ≥30% 持续 "
                                     "≥5 m"
                                     + ("＋攀坎" if _drawn
                                        else "（无攀坎证据）"),
                })
        # 410 候选立项（v6.42，点云低带检出层）：候选只进清
        # 单、不落图定级（410 须正面证据，见体系 v1.6 §五）。
        if _lb_cands:
            try:
                import lidar_lowband as _lbm2
                _cand_items = _lbm2.candidate_items(_lb_cands, proj)
                _s_items.extend(_cand_items)
                print(f"  核勘接线：410 候选 {len(_cand_items)} 片"
                      "（点云低带检出，只立项不落图，v6.42）")
            except Exception as _e:
                print(f"  核勘接线：410 候选立项跳过（{_e}）")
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
        # 双诊断图（v6.42，体系 v1.6 第六节标准交付形态）：
        # 实际冠层覆盖图 ＋ 预测通行性及置信度图，与主图同
        # 批交付；无点云覆盖时不产出（不拿冠层推断冒充实测）。
        if _lb_grid is not None:
            try:
                import lidar_lowband as _lbm3
                _diag = _lbm3.write_diag_maps(
                    base, _lb_grid, canopy_records, _lb_cands, decl)
                print(f"  双诊断图：{'、'.join(_diag)}"
                      "（冠层覆盖实测＋通行性预测/置信度）")
            except Exception as _e:
                print(f"  双诊断图跳过（{_e}）")
        import map_qc as _mqc
        _qctx = {
            "title": title, "lat": lat, "lon": lon, "scale": scale,
            "proj": proj,
            "png_path": f"{base}.png",
            "interval": args.interval, "style": style,
            "decl_deg": decl, "decl_src": decl_src,
            "elev_source": elev_source,
            "paper": (lambda _s: {
                "sheet_mm": [round(_s[0]), round(_s[1])],
                "fit": _paper_fit(_s[0], _s[1])[0],
                "orientation": _paper_fit(_s[0], _s[1])[1]})(
                    _sheet_size_mm(half_w, half_h, scale,
                                   body_only=args.body_only)),
            "north_color": args.north_color,
            "half_w": half_w, "half_h": half_h, "date": _date,
            "has_course": bool(course),
            "areas": areas, "canopy_records": canopy_records,
            "roads": roads, "waters_line": waters_line,
            "barriers": barriers, "railways": railways,
            "powerlines": powerlines, "aerialways": aerialways,
            "cliffs": cliffs, "buildings_n": len(buildings),
            "buildings": buildings,
            "building_fills": classify_building_fills(buildings),
            "points": [p for p in points
                       if p[2] not in ("bench", "picnic_table")],
            "peaks_n": len(peaks),
            "oob_n": len(oob), "oob_corridors": oob_corridors,
            "veg_merge": veg_merge_stats,
            "elev": elev,
            "weak_paths_n": len(_road_items),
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
            "sea_fill": _sea_fill_map(
                areas, 4 * half_w * half_h,
                frame_poly=Polygon([(-half_w, -half_h),
                                    (half_w, -half_h),
                                    (half_w, half_h),
                                    (-half_w, half_h)])),
            "buildings": buildings, "roads": roads,
            "road_levels": road_levels,
            "road_symbols": [r["symbol"] for r in road_records],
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
        # Event Audit 精简版）。D2 修复（2026-11-16 故障排查）：生成
        # 端在自选模式下同样会安放起/终点并画进图面、controls 与
        # IOF XML，审计若再报 NO_START/NO_FINISH 错误便与成品自相
        # 矛盾。改为：起/终点一律进检查序列；未显式指定的标 auto，
        # 审计降为「提示」（AUTO_START/AUTO_FINISH）；只有真正缺失
        # 或终点退化为与起点同位时才报错。
        try:
            import course_audit
            custom = bool(args.points)
            start_ok = True
            finish_ok = True
            auto_start = custom and args.start_pt is None
            auto_finish = custom and args.finish_pt is None
            if finish[:2] == start[:2]:
                finish_ok = False   # 终点退化为与起点同位 = 无终点
                auto_finish = False
            apts = []
            if start_ok:
                apts.append({"role": "start", "num": None, "code": None,
                             "x": start[0], "y": start[1],
                             "desc": start[2], "auto": auto_start})
            for i, c in enumerate(controls):
                apts.append({"role": "control", "num": i + 1,
                             "code": codes[i], "x": c[0], "y": c[1],
                             "desc": c[2]})
            if finish_ok:
                apts.append({"role": "finish", "num": None, "code": None,
                             "x": finish[0], "y": finish[1],
                             "desc": finish[2], "auto": auto_finish})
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
    # 要素出路台账（v6.36，素材不无声消失）：抓到的要素只
    # 有三条出路——落图、进核勘清单、名目省略（标准/口径
    # 明说不逐个画者，逐条列于日志末）。按类对账打印，
    # 抓取数与落图数差距大的类即下轮排查对象。
    try:
        from collections import Counter as _Ctr
        _fetched = _Ctr()
        for _e in elements:
            _t = _e.get("tags", {})
            if _e.get("type") == "node" \
                    and _t.get("natural") == "tree":
                _fetched["单株树 natural=tree"] += 1
            elif _t.get("highway") == "steps":
                _fetched["台阶 highway=steps"] += 1
            elif _t.get("landuse") == "flowerbed" \
                    or _t.get("leisure") == "flowerbed":
                _fetched["花坛 flowerbed"] += 1
            elif _e.get("type") == "way" and _t.get("barrier"):
                _fetched["线状障碍 barrier=*（way）"] += 1
            elif _t.get("natural") in ("wood", "scrub") \
                    or _t.get("landuse") == "forest":
                _fetched["林地/灌木 wood/scrub/forest"] += 1
        _drawn = {
            "单株树 natural=tree":
                sum(1 for _x, _y, _k in points if _k == "tree"),
            "台阶 highway=steps":
                sum(1 for _h, _c in roads if _h == "steps"),
            "花坛 flowerbed":
                sum(1 for _k, _p in areas if _k == "flowerbed"),
            "线状障碍 barrier=*（way）": len(barriers),
            "林地/灌木 wood/scrub/forest":
                sum(1 for _k, _p in areas
                    if _k in ("forest", "veg_slow", "veg_walk",
                              "veg_fight")),
        }
        print("  要素出路台账（抓取 → 落图）：")
        for _cls, _n in _fetched.items():
            print(f"    {_cls}：抓取 {_n} → 落图 "
                  f"{_drawn.get(_cls, 0)}")
        print("    名目省略（口径明说不逐个画）：住宅后院泳池群"
              "（密度制判建成区面）；access=private/废弃道路"
              "（按地面实况符号绘制，通行性由紫区/核勘项承载，"
              "v6.37 前「灰线表达」口径退役）；林冠面/林地/水面/"
              "建筑内单株树"
              "（地面自有表达）；成簇单株树超出间距者（开阔地"
              "由 402 点屏表达）；小面积林冠碎面（核勘清单汇"
              "总计数，不逐项）")
    except Exception as _e:
        print(f"  要素出路台账跳过（{_e}）")
    # 治理 G3/G4 导出：阶段追溯＋变更记录＋工序状态随图
    # 落盘（governance-trace.json / governance-changes
    # .json 与地图同目录）；未登记的关键工序标 not-run，
    # 与「运行了但无变化」严格区分。
    try:
        _gov.TRACE.snapshot("export", areas, canopy_draw)
        for _kp in ("lidar_lowband", "vegetation_db",
                    "contour_generalisation",
                    "unify_green_belts", "unify_bed_clusters",
                    "deep_grade_evidence_gate", "texture_r107",
                    "hard_surface_veg_cut",
                    "road_corridor_defence"):
            if _kp not in _gov.PROCS.states:
                _gov.PROCS.set(_kp, "not-run",
                               "本轮未执行到该工序")
        for _ln in _gov.PROCS.summary_lines():
            print(_ln)
        _all_changes = list(_gov.CHANGES.records) \
            + list(_gov.TRACE.derived)
        (out_dir / "governance-changes.json").write_text(
            json.dumps({"n": len(_all_changes),
                        "explicit": len(_gov.CHANGES.records),
                        "derived": len(_gov.TRACE.derived),
                        "records": _all_changes},
                       ensure_ascii=False, indent=1),
            encoding="utf-8")
        (out_dir / "governance-trace.json").write_text(
            json.dumps({"stages": _gov.TRACE.summary(),
                        "procs": _gov.PROCS.states},
                       ensure_ascii=False, indent=1),
            encoding="utf-8")
        print(f"  治理：阶段追溯 {len(_gov.TRACE.snaps)} 个"
              f"快照、变更记录 {len(_all_changes)} 条"
              f"（显式 {len(_gov.CHANGES.records)}＋派生 "
              f"{len(_gov.TRACE.derived)}）已写入 "
              f"governance-trace.json / "
              f"governance-changes.json")
    except Exception as _ge:
        print(f"  治理导出跳过（{_ge}）")
    print(f"完成：{base}.png / .pdf / -controls.txt")


if __name__ == "__main__":
    main()
