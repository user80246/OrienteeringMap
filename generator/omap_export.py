"""OOM 工程导出（.omap）——生成器 → OpenOrienteering Mapper 的单向桥。

把一次生成的**地形内容**（不含线路/检查点）导出为一份 .omap
文件：在 OpenOrienteering Mapper（下称 OOM，OCAD 的免费开源
替代）中打开后，全部地物是可编辑的矢量对象，并带地理配准落在
真实坐标上，供在 OOM 里精修出图。单向：OOM 里改完的图不回流
本生成器（格式与数据模型不同），流程口径 = 生成与实勘修正在
本生成器/编辑器完成、最后一步才过桥精修。

格式依据（2026-11-10 研究，见 reference/omap-format-research.md，
一手来源 = OpenOrienteering/mapper 仓库源码与官方文件）：
- .omap 不是 zip，而是**单文件纯 XML**（根 <map version="9">，
  命名空间 http://openorienteering.org/apps/mapper/xml/v2）。
- 对象坐标 = 原生单位 1/1000 mm 整数，X 右、Y 下；Path 对象
  固定带 <pattern rotation="0"><coord x="0" y="0"/></pattern>。
- 符号集：整份内嵌 Mapper 官方符号集（ISOM 2017-2 / ISSprOM
  2019，随 Mapper 项目按 GPLv3 授权，文件在 omap_data/，版权
  与许可见 omap_data/COPYING-GPLv3.txt 与 README 的 v6.21 节）；
  对象按符号的 ISOM 编号（code）在所选符号集内现查 id 引用，
  不硬编码 id（id 只在单份文件内有效）。复制时剥离各符号的
  <description>（IOF 规范原文文字，不转载）与 <icon>（可再生
  的渲染图），只保留图形定义。
- 地理配准：投影取 UTM（PROJ 串 + 参数 + 三套参考点互相对应，
  参考点 = 图心，纸面参考点取 (0,0) 省略不写）；磁偏角 δ 写
  入 declination，并按 grivation = δ + 真北的格网方位角（等价
  于 δ − 格网收敛角的标准式）写入 grivation——OOM 的旋转以
  grivation 为准，只写 declination 会被它判不一致并改写。
  combined 比例因子 = UTM 参考点处点比例因子（pyproj 实测）
  × 比例尺，写入 grid_scale_factor 并在本模块反算坐标时用同
  一数值，保证文件内部自洽。
- 坐标同源：每个顶点与渲染走同一条数据链——管线投影坐标
  （Projector 帧）→ Projector.inverse 还原经纬度 → pyproj 精确
  投影到 UTM → 按 OOM 变换公式的逆变换得纸面原生坐标。不另起
  取数路径；对象几何就是综合后、渲染器所画的那一份（等高线
  取 contour_pack 成品线，建筑取 building_draw_parts 的可绘
  部分，面/建筑按图框裁剪——与渲染的图面范围一致）。

逐类映射（code 为 ISOM 2017-2 / ISSprOM 2019-2 编号；符号集
里缺号时按回退链取第一个存在且类型兼容者，最终回退：点 115、
线 101、面 401，并在统计里记名）：
- 面：water→301、marsh→308、sand→213（Sandy ground）、
  open/park→401、orchard→413、forest→405、veg_slow→406、
  veg_walk→408、veg_fight→410、bare_rock→213、scree→211、
  paved→501；林冠定级面同 OSM 植被面口径（406/408/410）。
- 禁区：短距离→520（禁入面，实填，与 ISSprOM 成图口径一
  致）；林地→709（禁区面，紫线纹；本生成器渲染为竖条纹，
  官方符号集只有斜线纹，最接近者，差异记 README）。
- 线：等高线→101、计曲线→102（计曲线判定与渲染同规：
  round(level/interval) % 5 == 0）；水系线 常年→305、间断
  →306；道路六级见 ROAD_CODES（标准集小径只有 505/506/507
  三级，⑤⑥在 OOM 里同为 507，原级别靠对象标签保留）；
  铁路→509、输电线/索道→510（ISOM 510 本就含 cableway）、
  墙→513（ISSprOM 513.1）、栅栏→516、树篱 ISSprOM→410.1 /
  ISOM→416、悬崖→201（不可跨悬崖，成品图惯例）。
  retaining_wall 在渲染器里从简按栅栏式样画，OOM 里按语义
  给墙符号（刻意的一处升级，对象标签仍记原 kind）。
- 点：tree→417、rock→204、spring→312、drinking_water→311、
  fountain→311、cave→214、tower/water_tower→524、
  landmark→526（ISSprOM 名含 memorial/monument）、
  bench/picnic_table→531（标准集无此二者的专用符号——与编辑
  器侧查证一致——用 531 特殊人造地物兜底）。
- 山顶：林地 = 603.0 高程点 + 603.1 高程注记文本对象；
  短距离集无 603 → 115 点 + ele 标签承载高程值。
- 桥不单独成对象：桥段本就是道路几何的一部分（organize 已
  把桥线并入 roads），在统计里记为「并入道路」。

每个对象带 <tags><t k="finch">类别</t></tags> 溯源标签（如
road:L3、veg:408、contour:index），在 OOM 里可按标签筛选，
本类别的原分类不因符号回退而丢失。
"""

import copy
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from pyproj import Geod, Proj, Transformer
from shapely.geometry import MultiPolygon
from shapely.geometry import box as _frame_box

NS = "http://openorienteering.org/apps/mapper/xml/v2"
ET.register_namespace("", NS)


def _q(tag):
    return f"{{{NS}}}{tag}"


DATA_DIR = Path(__file__).resolve().parent / "omap_data"
SET_FILES = {
    ("forest", "10000"): "omap_symbols_isom10000.omap",
    ("forest", "15000"): "omap_symbols_isom15000.omap",
    ("sprint", "4000"): "omap_symbols_isspr.omap",
}
SET_LABELS = {
    ("forest", "10000"): "ISOM 2017-2（1:10000）",
    ("forest", "15000"): "ISOM 2017-2（1:15000）",
    ("sprint", "4000"): "ISSprOM 2019（1:4000）",
}

# ---------- 符号映射（code 回退链） ----------
AREA_CODES = {
    "water": ["301", "302"], "marsh": ["308", "307"],
    "sand": ["213"], "open": ["401"], "park": ["401"],
    "orchard": ["413", "414"], "forest": ["405"],
    "veg_slow": ["406"], "under_slow": ["407"], "veg_walk": ["408"],
    "under_fight": ["409"],
    "veg_fight": ["410", "411"], "bare_rock": ["213"],
    "scree": ["211", "210", "212"], "paved": ["501"],
    "residential": ["501"],
    "campus": ["501"], "flowerbed": ["520"],
    # v6.39 新类：施工=临时禁区口径（709），屋顶棚盖=526，
    # 跑道环带=碎石面，储罐=塔类候选（无面积符号时回退链兜底）
    "construction": ["709", "520"], "roof": ["526", "501"],
    "track": ["211", "210", "212"],
    "storage_tank": ["525", "524"],
}
OOB_CODES = {"sprint": ["520", "709"], "forest": ["709", "520"]}
CONTOUR_CODES = ["101"]
CONTOUR_INDEX_CODES = ["102", "101"]
CONTOUR_FORM_CODES = ["103"]
WATERLINE_CODES = ["305", "304"]
WATERLINE_INTERM_CODES = ["306", "305"]
ROAD_CODES_FOREST = {
    1: ["503"], 2: ["504", "505"], 3: ["505"],
    4: ["506"], 5: ["507", "506"], 6: ["507", "506"],
}
ROAD_L1_MAJOR_FOREST = ["502", "503"]     # motorway/trunk/primary
ROAD_L1_TRACK_FOREST = ["504", "503"]
ROAD_CODES_SPRINT = {
    1: ["501.8", "501.7"], 2: ["505.2", "505.1"],
    3: ["505.1", "506"], 4: ["506", "507"],
    5: ["507"], 6: ["507"],
}
ROAD_L1_MAJOR_SPRINT = ["501.19", "501.9", "501.8"]
ROAD_L1_TRACK_SPRINT = ["505.2", "505.1"]

# v6.37 双轴符号 → OOM 符号候选链（按图式分开；501/505 短
# 距离成带符号在 OOM 里是线符号近似，与 PNG 主图口径不同，
# 以符号集实际可用者为准）
SYMBOL_CODES = {
    "forest": {
        "502": ["502", "503"], "503": ["503"],
        "504": ["504", "503"], "505": ["505"],
        "506": ["506"], "507": ["507", "506"],
        "508": ["508", "507"],
        "532": ["532"],
    },
    "sprint": {
        "501": ["501.19", "501.9", "501.8"],
        "505": ["505.2", "505.1"],
        "506": ["506", "507"], "507": ["507"],
        "532": ["532"],
    },
}
RAILWAY_CODES = ["509", "509.1"]
POWERLINE_CODES = ["510"]
BARRIER_CODES = {
    "wall": {"forest": ["513"], "sprint": ["513.1", "513"]},
    "fence": {"forest": ["516", "518"], "sprint": ["516", "518"]},
    "hedge": {"forest": ["416"], "sprint": ["410.1", "416"]},
}
CLIFF_CODES = ["201", "202"]
POINT_CODES = {
    "tree": ["417", "418"], "tree_dot": ["417", "418"],
    "rock": ["204", "205"],
    "spring": ["312", "311"], "drinking_water": ["311", "312"],
    "fountain": ["311"], "cave": ["214"],
    "tower": ["524", "525"], "water_tower": ["524", "525"],
    "landmark": ["526", "530", "531"],
    "bench": ["531", "530"], "picnic_table": ["531", "530"],
}
PEAK_DOT_FOREST = ["603.0", "115"]
PEAK_TEXT_FOREST = ["603.1"]
PEAK_DOT_SPRINT = ["115"]
FALLBACK = {1: "115", 2: "101", 4: "401"}   # 按符号类型兜底


# ---------- 符号集 ----------
_set_cache = {}


def _load_set(style, scale):
    if style == "sprint":
        key = ("sprint", "4000")
    else:
        key = ("forest", "15000" if scale >= 12500 else "10000")
    if key in _set_cache:
        return _set_cache[key]
    path = DATA_DIR / SET_FILES[key]
    root = ET.parse(path).getroot()
    colors = root.find(_q("colors"))
    symbols = root.find(_q("barrier")).find(_q("symbols"))
    code_map = {}
    for s in symbols.findall(_q("symbol")):
        code = s.get("code")
        if code and code not in code_map:
            code_map[code] = (int(s.get("id")), int(s.get("type")))
    out = (key, colors, symbols, code_map)
    _set_cache[key] = out
    return out


def _clean_symbols(symbols):
    """剥离 <description>（IOF 规范原文）与 <icon>（可再生渲染
    图）：只保留符号图形定义，文件也显著变小。"""
    symbols = copy.deepcopy(symbols)
    for s in symbols.findall(_q("symbol")):
        for child in list(s):
            if child.tag in (_q("description"), _q("icon")):
                s.remove(child)
    return symbols


# ---------- 地理配准与坐标换算 ----------
class _Georef:
    """OOM 变换（源码公式）的逆运算：经纬度 → 纸面原生坐标。

    正变换（Mapper 内部）：P_proj = T(C) · Rot(−g) · (s, −s)
    · P_mm，本类做其逆。s = grid_scale_factor × scale/1000，
    grid_scale_factor 取 UTM 在图心处的点比例因子（pyproj）。
    """

    def __init__(self, lat0, lon0, scale, decl_deg):
        self.lat0, self.lon0 = lat0, lon0
        self.scale = int(scale)
        zone = int((lon0 + 180.0) // 6) + 1
        self.zone = zone
        self.north = lat0 >= 0
        epsg = (32600 if self.north else 32700) + zone
        self.tr = Transformer.from_crs(4326, epsg, always_xy=True)
        self.E0, self.N0 = self.tr.transform(lon0, lat0)
        k0 = float(Proj(f"EPSG:{epsg}").get_factors(lon0, lat0)
                   .meridional_scale)
        self.grid_factor = round(k0, 6)
        # 真北在格网坐标里的方位角（向正北走 1 km 数值求）：
        # grivation = δ − 收敛角 = δ + 该方位角（符号推导见
        # 模块头注与研究报告 §3.5，两式等价）。
        _lo, _la, _ = Geod(ellps="WGS84").fwd(lon0, lat0, 0.0, 1000.0)
        _e1, _n1 = self.tr.transform(_lo, _la)
        b_north = math.degrees(math.atan2(_e1 - self.E0, _n1 - self.N0))
        self.declination = round(float(decl_deg), 2)
        self.grivation = round(self.declination + b_north, 2)
        self._s = self.grid_factor * self.scale / 1000.0
        _g = math.radians(self.grivation)
        self._cg, self._sg = math.cos(_g), math.sin(_g)

    def georef_element(self):
        geo = ET.Element(_q("georeferencing"),
                         {"scale": str(self.scale)})
        if self.declination:
            geo.set("declination", f"{self.declination:.2f}")
        if self.grivation:
            geo.set("grivation", f"{self.grivation:.2f}")
        if self.grid_factor != 1:
            geo.set("grid_scale_factor", f"{self.grid_factor:.6f}")
        pc = ET.SubElement(geo, _q("projected_crs"), {"id": "UTM"})
        spec = ET.SubElement(pc, _q("spec"), {"language": "PROJ.4"})
        spec.text = (f"+proj=utm +datum=WGS84 +zone={self.zone}"
                     + ("" if self.north else " +south"))
        par = ET.SubElement(pc, _q("parameter"))
        par.text = f"{self.zone} {'N' if self.north else 'S'}"
        rp = ET.SubElement(pc, _q("ref_point"))
        rp.set("x", f"{self.E0:.6f}")
        rp.set("y", f"{self.N0:.6f}")
        gc = ET.SubElement(geo, _q("geographic_crs"),
                           {"id": "Geographic coordinates"})
        gspec = ET.SubElement(gc, _q("spec"), {"language": "PROJ.4"})
        gspec.text = "+proj=latlong +datum=WGS84"
        rpd = ET.SubElement(gc, _q("ref_point_deg"))
        rpd.set("lat", f"{self.lat0:.8f}")
        rpd.set("lon", f"{self.lon0:.8f}")
        return geo

    def to_native(self, lats, lons):
        """经纬度数组 → 纸面原生坐标（1/1000 mm 整数）数组对。"""
        E, N = self.tr.transform(np.asarray(lons, dtype=float),
                                 np.asarray(lats, dtype=float))
        dx, dy = E - self.E0, N - self.N0
        rx = dx * self._cg - dy * self._sg
        ry = dx * self._sg + dy * self._cg
        ix = np.round(rx / self._s * 1000.0).astype(np.int64)
        iy = np.round(-ry / self._s * 1000.0).astype(np.int64)
        return ix, iy


def _pipeline_to_latlon(proj, xs, ys):
    """Projector 帧坐标数组 → 经纬度数组（Projector.inverse 的
    向量化同式实现，同一套 kx/ky/偏角参数，不另立口径）。"""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    if proj.decl:
        ux = xs * proj._cos + ys * proj._sin
        uy = -xs * proj._sin + ys * proj._cos
    else:
        ux, uy = xs, ys
    return proj.lat0 + uy / proj.ky, proj.lon0 + ux / proj.kx


# ---------- 几何归一化 ----------
def _convert(gr, proj, pts):
    """管线坐标点列 → 原生坐标点列（去相邻重复点）。"""
    if not pts:
        return []
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    lats, lons = _pipeline_to_latlon(proj, xs, ys)
    ix, iy = gr.to_native(lats, lons)
    out = []
    for a, b in zip(ix, iy):
        p = (int(a), int(b))
        if not out or out[-1] != p:
            out.append(p)
    return out


def _is_closed(pts, tol=1e-6):
    return len(pts) >= 3 and abs(pts[0][0] - pts[-1][0]) <= tol \
        and abs(pts[0][1] - pts[-1][1]) <= tol


def _encode_coords(subpaths):
    """subpaths = [(点列, 是否闭合)]；闭合子路径末点重复首点
    并带 flags=18（Hole 16 + Close 2），面要素首子路径为外
    轮廓、其余为孔洞（格式约定）。"""
    parts, total = [], 0
    for pts, closed in subpaths:
        for i, (x, y) in enumerate(pts):
            seg = f"{x} {y}"
            if closed and i == len(pts) - 1:
                seg += " 18"
            parts.append(seg + ";")
            total += 1
    el = ET.Element(_q("coords"), {"count": str(total)})
    el.text = "".join(parts)
    return el


def _obj(symbol_id, otype, subpaths=None, point=None, text=None,
         tag=None, extra_tags=None):
    o = ET.Element(_q("object"),
                   {"type": str(otype), "symbol": str(symbol_id)})
    if otype == 4:
        o.set("rotation", "0")
        o.set("h_align", "1")
        o.set("v_align", "2")
        o.append(_encode_coords([([point], False)]))
        t = ET.SubElement(o, _q("text"))
        t.text = text
    elif otype == 0:
        o.append(_encode_coords([([point], False)]))
    else:
        o.append(_encode_coords(subpaths))
        pat = ET.SubElement(o, _q("pattern"), {"rotation": "0"})
        ET.SubElement(pat, _q("coord"), {"x": "0", "y": "0"})
    if tag or extra_tags:
        tags = ET.SubElement(o, _q("tags"))
        if tag:
            t = ET.SubElement(tags, _q("t"), {"k": "finch"})
            t.text = tag
        for k, v in (extra_tags or {}).items():
            t = ET.SubElement(tags, _q("t"), {"k": k})
            t.text = str(v)
    return o


def _poly_subpaths(gr, proj, poly):
    """一个 shapely Polygon → [(原生点列, True)]（外环 + 内环）。"""
    subs = []
    rings = [list(poly.exterior.coords)]
    rings += [list(r.coords) for r in poly.interiors]
    for ring in rings:
        conv = _convert(gr, proj, ring)
        if len(conv) >= 2:
            subs.append((conv, True))
    return subs


def _parts(geom):
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return list(geom.geoms)
    return []


def _clip(geom, frame):
    try:
        g = geom.intersection(frame)
    except Exception:
        try:
            g = geom.buffer(0).intersection(frame)
        except Exception:
            return []
    return _parts(g)


def _fallback_contours(elev, interval):
    """综合失败时的兜底（与渲染器回退同口径：平滑网格 + 按层
    取线段；不做水面掩膜，属罕见路径，见 README）。返回
    [(level, coords)]。"""
    import orienteering_map as _om
    xs, ys, grid = _om._smooth_grid(*elev)
    emin, emax = float(np.nanmin(grid)), float(np.nanmax(grid))
    if emax - emin < interval:
        return []
    levels = np.arange(math.floor(emin / interval) * interval,
                       emax, interval)
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    fig = Figure()
    cs = fig.add_subplot(111).contour(xs, ys, grid, levels=levels)
    out = []
    for lev, segs in zip(cs.levels, cs.allsegs):
        for seg in segs:
            if len(seg) >= 2:
                out.append((float(lev), [tuple(p) for p in seg]))
    return out


# ---------- 主出口 ----------
def export_omap(out_path, ctx):
    """ctx 键：title, proj, lat, lon, scale, style, interval,
    decl_deg, half_w, half_h, areas, canopy, oob, buildings,
    roads, road_levels（v6.37 起优先 road_symbols 双轴符号
    名，levels 仅作旧口径回退）, waters_line, barriers, railways,
    powerlines, aerialways, cliffs, points, peaks,
    contour_pack, elev。
    返回 (路径字符串, 统计字典)。统计含每类「管线计数 →
    对象计数」与回退/取舍记名，供验收对照表使用。"""
    proj = ctx["proj"]
    style = ctx["style"]
    scale = int(ctx["scale"])
    frame = _frame_box(-ctx["half_w"], -ctx["half_h"],
                       ctx["half_w"], ctx["half_h"])
    key, colors_src, symbols_src, code_map = _load_set(style, scale)
    notes_fb = []            # 回退/取舍记名
    resolved = {}            # (链名) -> 实际用 code

    _noted = set()

    def pick(codes, want_types, label):
        for c in codes:
            hit = code_map.get(c)
            if hit and hit[1] in want_types:
                if codes[0] != c and label not in _noted:
                    _noted.add(label)
                    notes_fb.append(f"{label}：符号 {codes[0]} 在"
                                    f"符号集缺失/类型不合，改用 {c}")
                resolved[label] = c
                return hit[0]
        fb = FALLBACK[want_types[0]]
        if label not in _noted:
            _noted.add(label)
            notes_fb.append(f"{label}：回退链全缺，兜底用 {fb}")
        resolved[label] = fb
        return code_map[fb][0]

    gr = _Georef(ctx["lat"], ctx["lon"], scale, ctx["decl_deg"])
    objects = []
    stats = {}

    def bump(cat, field):
        stats.setdefault(cat, {"pipeline": 0, "objects": 0})
        stats[cat][field] += 1

    def add_area(cat, tag, geom, codes, want=(4, 16)):
        """面要素：按图框裁剪、逐 part 成对象。"""
        sid = pick(codes, want, tag)
        n_in = 0
        for part in _parts(geom):
            n_in += 1
            bump(cat, "pipeline")
            for cp in _clip(part, frame):
                subs = _poly_subpaths(gr, proj, cp)
                if subs:
                    objects.append(_obj(sid, 1, subpaths=subs,
                                        tag=tag))
                    bump(cat, "objects")
        return n_in

    def add_line(cat, tag, coords, codes):
        bump(cat, "pipeline")
        if len(coords) < 2:
            return
        closed = _is_closed(coords)
        pts = list(coords)
        if closed and not (pts[0] == pts[-1]):
            pts = pts + [pts[0]]
        conv = _convert(gr, proj, pts)
        if len(conv) >= 2:
            sid = pick(codes, (2, 16), tag)
            objects.append(_obj(sid, 1, subpaths=[(conv, closed)],
                                tag=tag))
            bump(cat, "objects")

    # ===== 绘制顺序与渲染器 zorder 对齐：面 → 线 → 点 =====
    # 1) 林冠定级面（背景层）
    for kind, poly in ctx["canopy"]:
        cat = f"canopy:{kind}"
        add_area(cat, f"canopy:{kind}", poly,
                 AREA_CODES.get(kind, ["401"]))
    # 2) OSM 面：405 先行（渲染在冠层之下的背景面），其余随后
    # 导出从渲染口径（v6.40，Camosun 复拆 §3）：渲染时林地
    # 405 白只是底子、有效等级由冠层定级面给出；.omap 若整
    # 面导 405，编辑器里 bog 会读成全白可奔跑——林地面先
    # 按冠层并集裁掉已被定级覆盖的部分，405 只留残余。
    _canopy_u = None
    try:
        if ctx.get("canopy"):
            from shapely.ops import unary_union as _uu_o
            _canopy_u = _uu_o([p for _k, p in ctx["canopy"]])
    except Exception:
        _canopy_u = None
    _forest_clipped = 0
    for want_forest in (True, False):
        for kind, poly in ctx["areas"]:
            if (kind == "forest") != want_forest:
                continue
            if kind == "forest" and _canopy_u is not None:
                try:
                    _resid = poly.difference(_canopy_u)
                    if _resid is None or _resid.is_empty:
                        _forest_clipped += 1
                        continue
                    if abs(_resid.area - poly.area) > 1.0:
                        _forest_clipped += 1
                    poly = _resid
                except Exception:
                    pass
            if kind == "water" and ctx.get("sea_fill"):
                # v6.31: export the land-clipped sea, same as rendered
                subs = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
                for q in subs:
                    for rq in ctx["sea_fill"].get(id(q), [q]):
                        add_area(f"area:{kind}", f"area:{kind}", rq,
                                 AREA_CODES.get(kind, ["401"]))
                continue
            _codes = AREA_CODES.get(kind, ["401"])
            if kind == "residential" and style == "sprint":
                _codes = ["520"]  # 短距离住宅地 = 禁入（v6.33）
            add_area(f"area:{kind}", f"area:{kind}", poly, _codes)
    # 3) 禁区
    for poly in ctx["oob"]:
        add_area("oob", "oob", poly, OOB_CODES[style])
    # 4) 等高线（综合成品线；无综合包时走兜底提取）
    cp = ctx["contour_pack"]
    if cp is not None and cp.get("lines"):
        clines = cp["lines"]
    elif cp is None:
        clines = _fallback_contours(ctx["elev"], ctx["interval"])
        if clines:
            notes_fb.append("等高线：综合包缺失，走兜底提取"
                            "（平滑网格，未做水面掩膜）")
    else:
        clines = []
    interval = float(ctx["interval"])
    for lev, coords in clines:
        is_idx = int(round(lev / interval)) % 5 == 0
        add_line("contour:index" if is_idx else "contour",
                 "contour:index" if is_idx else "contour", coords,
                 CONTOUR_INDEX_CODES if is_idx else CONTOUR_CODES)
    # 4b) 辅助等高线（v6.26，ISOM 103）
    if cp is not None:
        for coords in cp.get("form_lines") or []:
            add_line("contour:form", "contour:form", coords,
                     CONTOUR_FORM_CODES)
    # 5) 水系线
    for coords, interm, _wcls in ctx["waters_line"]:
        add_line("waterline:intermittent" if interm else "waterline",
                 "waterline:intermittent" if interm else "waterline",
                 coords,
                 WATERLINE_INTERM_CODES if interm else WATERLINE_CODES)
    # 6) 道路（v6.37 双轴符号优先；六级仅作旧口径回退）
    road_codes = ROAD_CODES_SPRINT if style == "sprint" \
        else ROAD_CODES_FOREST
    lv_major = ROAD_L1_MAJOR_SPRINT if style == "sprint" \
        else ROAD_L1_MAJOR_FOREST
    lv_track = ROAD_L1_TRACK_SPRINT if style == "sprint" \
        else ROAD_L1_TRACK_FOREST
    levels = ctx["road_levels"] or [None] * len(ctx["roads"])
    _road_syms = ctx.get("road_symbols")
    _bridges_absorbed = 0
    for _ri, ((hw, coords), lv) in enumerate(
            zip(ctx["roads"], levels)):
        if _road_syms and _ri < len(_road_syms):
            _sym = _road_syms[_ri]
            codes = SYMBOL_CODES[style].get(
                _sym, road_codes.get(lv or 3))
            add_line(f"road:{_sym}", f"road:{_sym}",
                     coords, codes)
            continue
        if lv == 1 and hw in ("motorway", "trunk", "primary"):
            codes = lv_major
        elif lv == 1 and hw == "track":
            codes = lv_track
        elif lv:
            codes = road_codes[lv]
        else:
            codes = road_codes[3]
        add_line(f"road:L{lv or '?'}", f"road:L{lv or '?'}",
                 coords, codes)
    _bridges_absorbed = len(ctx.get("bridges") or [])
    if _bridges_absorbed:
        stats["bridge"] = {"pipeline": _bridges_absorbed,
                           "objects": 0}
        notes_fb.append(f"桥 {_bridges_absorbed} 段：几何本就是道路"
                        "的一部分，不单独成对象（并入道路）")
    # 7) 铁路 / 输电线 / 索道
    for coords in ctx["railways"]:
        add_line("railway", "railway", coords, RAILWAY_CODES)
    for coords in ctx["powerlines"]:
        add_line("powerline", "powerline", coords, POWERLINE_CODES)
    for coords in ctx["aerialways"]:
        add_line("aerialway", "aerialway", coords, POWERLINE_CODES)
    # 8) 线状障碍（retaining_wall 语义上是墙：渲染器从简按
    # 栅栏式样画，OOM 里给墙符号更对——刻意的一处语义升级；
    # gate/bollard 等其余 kind 无更贴切的标准线符号，按栅栏）
    for bkind, coords in ctx["barriers"]:
        _bk = "wall" if bkind == "retaining_wall" else bkind
        codes = BARRIER_CODES.get(_bk, BARRIER_CODES["fence"])[style]
        add_line(f"barrier:{bkind}", f"barrier:{bkind}", coords, codes)
    # 9) 悬崖
    for coords in ctx["cliffs"]:
        add_line("cliff", "cliff", coords, CLIFF_CODES)
    # 10) 建筑（取渲染器同口径的可绘部分）
    import orienteering_map as _om
    for poly in ctx["buildings"]:
        bump("building", "pipeline")
        for cp in _clip(poly, frame):
            for dp in _om.building_draw_parts(cp)[0]:
                subs = _poly_subpaths(gr, proj, dp)
                if subs:
                    sid = pick(["521"], (4, 16), "building")
                    objects.append(_obj(sid, 1, subpaths=subs,
                                        tag="building"))
                    bump("building", "objects")
    # 11) 点地物（图框外不导：渲染同样不画）
    _pts_out = 0
    _pts_skip = 0
    for x, y, kind in ctx["points"]:
        # v6.40：长椅/野餐桌图面不画（无 ISOM/ISSprOM 长椅符
        # 号，v6.38 口径），导出同步跳过——旧版写成 531 ×
        # 与图面不一致（QE 框实测 84 个）。
        if kind in ("bench", "picnic_table"):
            _pts_skip += 1
            continue
        bump(f"point:{kind}", "pipeline")
        if not (-ctx["half_w"] <= x <= ctx["half_w"]
                and -ctx["half_h"] <= y <= ctx["half_h"]):
            _pts_out += 1
            continue
        conv = _convert(gr, proj, [(x, y)])
        if conv:
            sid = pick(POINT_CODES.get(kind, ["531", "530"]), (1,),
                       f"point:{kind}")
            objects.append(_obj(sid, 0, point=conv[0],
                                tag=f"point:{kind}"))
            bump(f"point:{kind}", "objects")
    if _pts_out:
        notes_fb.append(f"点地物 {_pts_out} 个在图框外，未导出"
                        "（渲染同样不画）")
    if _pts_skip:
        notes_fb.append(f"长椅/野餐桌 {_pts_skip} 个未导出"
                        "（图面不画长椅符号，v6.40 与图面统一）")
    # 12) 山顶（高程点 + 注记）
    for x, y, ele, _nm in ctx["peaks"]:
        bump("peak", "pipeline")
        if not (-ctx["half_w"] <= x <= ctx["half_w"]
                and -ctx["half_h"] <= y <= ctx["half_h"]):
            continue
        conv = _convert(gr, proj, [(x, y)])
        if not conv:
            continue
        _ele_tag = {"ele": ele} if ele else None
        if style == "sprint":
            sid = pick(PEAK_DOT_SPRINT, (1,), "peak")
            objects.append(_obj(sid, 0, point=conv[0], tag="peak",
                                extra_tags=_ele_tag))
        else:
            sid = pick(PEAK_DOT_FOREST, (1,), "peak")
            objects.append(_obj(sid, 0, point=conv[0], tag="peak",
                                extra_tags=_ele_tag))
            if ele:
                tsid = pick(PEAK_TEXT_FOREST, (8,), "peaktext")
                off = _convert(gr, proj,
                               [(x + 1.1 * scale / 1000.0, y)])
                objects.append(_obj(tsid, 4, point=off[0],
                                    text=str(ele), tag="peaktext"))
        bump("peak", "objects")

    # ===== 组装文件 =====
    root = ET.Element(_q("map"), {"version": "9"})
    notes = ET.SubElement(root, _q("notes"))
    notes.text = (f"{ctx['title']} | Finch 定向地图生成器 .omap "
                  f"导出（单向桥，供 OpenOrienteering Mapper 精修）"
                  f" | 符号集 {SET_LABELS[key]} © OpenOrienteering "
                  f"Mapper 项目（GPLv3，见 omap_data/COPYING-"
                  f"GPLv3.txt） | 地物带 finch 标签标明来源类别")
    root.append(gr.georef_element())
    root.append(copy.deepcopy(colors_src))
    barrier = ET.SubElement(root, _q("barrier"),
                            {"version": "6", "required": "0.6.0"})
    barrier.append(_clean_symbols(symbols_src))
    parts = ET.SubElement(barrier, _q("parts"),
                          {"count": "1", "current": "0"})
    part = ET.SubElement(parts, _q("part"), {"name": "default part"})
    objs = ET.SubElement(part, _q("objects"),
                         {"count": str(len(objects))})
    for o in objects:
        objs.append(o)
    templates = ET.SubElement(barrier, _q("templates"),
                              {"count": "0", "first_front_template": "0"})
    ET.SubElement(templates, _q("defaults"),
                  {"use_meters_per_pixel": "true",
                   "meters_per_pixel": "0", "dpi": "0", "scale": "0"})
    view = ET.SubElement(barrier, _q("view"))
    ET.SubElement(view, _q("grid"),
                  {"color": "#80646464", "display": "0",
                   "alignment": "0", "additional_rotation": "0",
                   "unit": "1", "h_spacing": "500", "v_spacing": "500",
                   "h_offset": "0", "v_offset": "0",
                   "snapping_enabled": "true"})
    tree = ET.ElementTree(root)
    tree.write(out_path, encoding="UTF-8", xml_declaration=True)
    stats["_total_objects"] = len(objects)
    stats["_symbol_set"] = SET_LABELS[key]
    stats["_georef"] = {"zone": gr.zone, "north": gr.north,
                        "declination": gr.declination,
                        "grivation": gr.grivation,
                        "grid_factor": gr.grid_factor,
                        "ref_e": gr.E0, "ref_n": gr.N0}
    stats["_fallbacks"] = notes_fb
    stats["_resolved"] = resolved
    if _forest_clipped:
        stats["_forest_canopy_clipped"] = _forest_clipped
    return str(out_path), stats
