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

from version import ENGINE_VERSION  # .omap notes 版本号单一出处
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
    # open_trees＝散树草坪 402（ISSprOM §4.4-402，v6.66
    # item14 NC-2 分流：达 100 m²/2.2 mm 门槛的散树草坪
    # 不再冒充无树 401）。
    "open_trees": ["402"],
    "orchard": ["413", "414"], "forest": ["405"],
    "veg_slow": ["406"], "under_slow": ["407"], "veg_walk": ["408"],
    "under_fight": ["409"],
    "veg_fight": ["410", "411"], "bare_rock": ["213"],
    "scree": ["211", "210", "212"], "paved": ["501"],
    # paved_trees＝铺装面＋散树点屏，地面身份铺装
    # （v6.66 item7 补 501；item15 NC-6：达 501.3 门槛
    # ——最小宽 2.2 mm/最小面积 6.25 mm²，§4.5-501.3
    # ——的连通分量导出 501.3，未达者并入 501，见
    # 2b 段分流；本表链为身份映射声明）。
    "paved_trees": ["501.3", "501"],
    "residential": ["501"],
    "flowerbed": ["520"],  # v6.62：campus 容器无面符号，不导出（见 _SKIP_KINDS）
    # v6.39 新类：施工=临时禁区口径（709），屋顶棚盖=522
    # Canopy（ISSprOM；旧值 526 是 Cairn 点符号、误配，
    # 2026-11-27 第六轮按规范订正），
    # 跑道环带=碎石面，储罐=塔类候选（无面积符号时回退链兜底）
    # v6.64 建筑通道批：roof → 522 只适用于未裁决的顶——已
    # 裁决的封闭顶（顶下无地面通路签名）不走本表，经
    # datasets/roof-verdicts 侧车在 _builtfix_final_pass 中
    # 转入 buildings 集合、走建筑分支 521；本表不得继续
    # 用于此三面（DECISION-MEMO.md §5）。
    "construction": ["709", "520"], "roof": ["522", "501"],
    "track": ["211", "210", "212"],
    "storage_tank": ["525", "524"],
    # 阶段二（乙）AREA_CODES 身份↔符号映射（2026-12-03，总纲
    # 冲突 3 裁决落地；依据全文见 phase123-work/areacodes/
    # kind-mapping.md）：三类此前不在表内、被旧兜底静默译作
    # 401。渲染端（PNG）三类均已按 520 橄榄口径落图，OMAP
    # 出口与图面不一致——本次按图面＋裁定补齐：
    #   garden＝展示花园/栽植面（leisure=garden：Rose Garden、
    #     大小采石场花园、Bloedel 温室）——PNG 整面橄榄实填
    #     （pal["garden"]=#9BB906 即 520 合成橄榄）；2026-11-26
    #     隔离带通则：花园展示床同属隔离带、默认 520；ISSprOM
    #     520 条文自带例子含 flower bed/private area。
    #   planting_bed＝栽植床/隔离带床体——PNG 已按 520 橄榄
    #     实填＋黑硬边落图（2026-11-26 本体落地轮），纯词表缺口。
    #   pitch_grass＝修剪草坪球场（sport=bowls 等）——sprint
    #     调色板橄榄 #9BB906（v6.52 GVOC 成图口径），同 520 色。
    "garden": ["520"], "planting_bed": ["520"],
    # pitch_grass 已降未决（phase4 批，2026-12-03）：QE 保龄球
    # 绿地（OSM way 37393597，sport=bowls）此前入表 520 的唯一
    # 依据是图面色板一致性——色板一致不构成符号身份证据（GPT
    # 一至三阶段审阅明确建议降未决，Lijian 2026-12-03 落锤）。
    # 处置同 forest_unknown：不入表、不默认 401、走 _area_codes
    # 未决通道报警＋.unresolved.json，等管理属性/用途/通行限制
    # 证据再定。PNG 端呈现另按地面覆盖处理（见 orienteering_map
    # PALETTES 注记：修剪草坪按 401 地面色呈现，不作身份断言）。
    # garden_unconfirmed 故意不入表（phase4 批，2026-12-03）：
    # garden 确认守卫的异常队列 kind——身份未确认，不许以任何
    # 符号冒充；同走未决通道报警＋侧车登记，PNG 端按待核查色
    # （veg_pending 同色）呈现。
    # forest_unknown 故意不入表：身份＝林地但无密度/通行性
    # 证据，405 是「典型开敞可跑林」的肯定语义、不许充未知
    # （B-11／ISSprOM 405 条文），401 冒充草坪更错——保持
    # 未决：导出时报警、不进 OMAP 对象集（见 _area_codes）。
}
# v6.62：容器型用地（大学/学校/医院 campus）无面符号——刻意
# 不导出，且不进未决报警通道（未决通道只收「符号裁定待定」
# 的 kind，如 green_ground；campus 是已定案的容器，白底、
# 无符号）。模块级定义：export_omap 内的 _area_codes 与
# summarize_unresolved 共用同一集合（v6.64 页脚警告）。
_SKIP_KINDS = {"campus"}


def summarize_unresolved(areas, canopy, sea_fill, frame_poly=None):
    """未决 kind 汇总（v6.64 页脚警告，FOOTER-WARNING-DESIGN.md）。

    口径（v6.66 验收复核写明）：未决＝AREA_CODES 无符号
    裁定的 kind，逐面计数至导出时点仍存活的管线面。
    PNG 色板呈现不构成符号裁定——green_ground（#CDFABE
    植被地面呈现）、pitch_grass（401 地面色呈现）、
    garden_unconfirmed（待核查色呈现）均无 AREA_CODES
    条目、不进 OMAP 对象集，照计未决，页脚「pending
    verification」与侧车/notes 同数披露，不因图面有色
    而隐藏，也不把已裁定 kind 计入。green_ground 面数
    在 v6.66 QE 由 0 增至 662 不是口径变更：正射身份
    层面此前被 NE 小场片裸 zip 截断尾面连带删掉大半，
    zip 守关修复后身份面存活至导出，未决披露随之如实
    显形（见 item5 报告）。

    与 export_omap() 内的 _area_codes 完全相同的规则、同一遍
    遍历：_SKIP_KINDS（{"campus"}）排除且不报警；AREA_CODES
    查表；未映射 kind → 面数＋1、面积累加图框内面积
    （v6.66 item6 起 frame_poly 裁剪口径，页脚/侧车/
    notes 同数；旧裁剪前管线面积口径使 UBC 页脚虚高
    12 倍）。遍历的 kind 来源与
    _area_codes 的三处调用点一致：林冠定级面（canopy）、
    sea_fill 分片的水面、area 面；其中 veg_pending（待勘浅蓝
    工作图专用类）与 construction（已撤 709、按底层地面落
    图）两类在 export_omap 里先于 _area_codes 跳过（只注记、
    不计未决），此处同样跳过。返回 {kind: {"faces": n,
    "area_m2": round(a, 1)}}；无未决 kind 时返回 {}。

    用途：main() 在 final_finish 之后、draw_map 之前调一次，
    传给 draw_map（页脚）与 export_omap（侧车）——一次计算、
    两处共用，数字不可能漂移。export_omap 被其他调用方直接
    调用时无汇总传入，内部用同一函数现算（回退路径，同一
    函数、同一口径）。本函数为纯汇总，不写盘、不打印。
    """
    try:  # fix6 exclusive union areas, same builder as gate
        import ground_identity as _gi6
        _t,_i=_gi6.unresolved_table(areas,canopy,frame_poly,AREA_CODES,_SKIP_KINDS)
        # sea_fill water faces: fall through to legacy only if present unmapped
        if not sea_fill:
            return _t
    except Exception as _e6:
        print(f"警告：未决互斥汇总失败，回退旧口径 {_e6!r}", file=__import__("sys").stderr)
    _out = {}

    def _count(kind, geom):
        if kind in _SKIP_KINDS:
            return
        if AREA_CODES.get(kind) is not None:
            return
        try:
            # v6.66 item6：面积按图框裁剪计。旧口径累加
            # 裁剪前管线面积——OSM 林地大面伸出图框数 km，
            # UBC 页脚未决 1,292,396 m²（图框 180 万）
            # 而图面实际 108,262 m²，账面误导 12 倍；
            # 用户图 90 面／238 万 m² 同此因。frame_poly
            # 缺省时维持旧口径（其他调用方兼容）。
            if frame_poly is not None:
                _a = float(geom.intersection(frame_poly).area)
                if _a < 1.0:
                    return
            else:
                _a = float(geom.area)
        except Exception:
            _a = 0.0
        _rec = _out.setdefault(kind, [0, 0.0])
        _rec[0] += 1
        _rec[1] += _a

    for _kind, _poly in canopy or []:
        _count(_kind, _poly)
    for _kind, _poly in areas or []:
        if _kind in ("veg_pending", "construction"):
            continue
        if _kind == "water" and sea_fill:
            from shapely.geometry import MultiPolygon as _MP
            _subs = list(_poly.geoms) \
                if isinstance(_poly, _MP) else [_poly]
            for _q in _subs:
                for _rq in sea_fill.get(id(_q), [_q]):
                    _count(_kind, _rq)
            continue
        _count(_kind, _poly)
    return {k: {"faces": n, "area_m2": round(a, 1)}
            for k, (n, a) in sorted(_out.items())}
OOB_CODES = {"sprint": ["520", "709"], "forest": ["520", "709"]}
# v6.63：森林图种的永久禁入地也画 520 橄榄（与短距离同法），
# 709 只留给临时比赛禁入区——此前森林优先 709 是错的。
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
        "532": ["532.1", "532"],
    },
    "sprint": {
        "501": ["501.19", "501.9", "501.8"],
        "505": ["505.2", "505.1"],
        "506": ["506", "507"], "507": ["507"],
        # ISSprOM 符号集的台阶线符号是按宽分档的
        # 532.6–532.9（ plain 532 非线型）——旧链只给
        # ["532"] 永远命不中线型，台阶整类不导（engine-
        # landing 第三轮缺陷 1 子项）。
        "532": ["532.7", "532.6", "532.8", "532.9", "532"],
    },
}
RAILWAY_CODES = ["509", "509.1"]
POWERLINE_CODES = ["510"]
BARRIER_CODES = {
    "wall": {"forest": ["513"], "sprint": ["513.1", "513"]},
    "fence": {"forest": ["516", "518"], "sprint": ["516", "518"]},
    "hedge": {"forest": ["416"], "sprint": ["410.1", "416"]},
    # 第十四轮（多画自查 §7）：混凝土防撞墩带不是栅栏——
    # 按低墙 513.1 出口（与 draw_map 绘制分支同口径）。
    "jersey_barrier": {"forest": ["513"], "sprint": ["513.1", "513"]},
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
    contour_pack, elev。可选键 unresolved_summary（未决汇总，
    与 PNG 页脚同份）与 grading_anchor_note（v6.66 外国地
    判级提示，与页脚同文）：两者非空时写入 .omap 本体
    notes 节点，未决警告不再只存在于侧车。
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

    # 未映射 kind（阶段二乙，2026-12-03）：取消静默兜底。
    # AREA_CODES 无条目的 kind 不再译作 401——逐 kind 累计
    # （面数/管线面积），导出末尾报警入 notes_fb＋统计＋
    # .omap.unresolved.json 侧车，几何不进 OMAP 对象集，
    # 图面与账面都不冒充任何符号（先例：veg_pending 不导）。
    # v6.64 页脚警告：调用方（main）可在 final_finish 之后、
    # draw_map 之前用 summarize_unresolved() 一次算出未决汇总
    # 经 ctx["unresolved_summary"] 传入；传入时（非 None，含
    # 空汇总 {}）本函数以该汇总写侧车，内部不再累计——页脚与
    # 侧车由同一份汇总生成，数字不可能漂移。无汇总传入时沿用
    # 内部累计（回退路径，同一函数、同一口径）。
    _unresolved = {}
    _summary_in = ctx.get("unresolved_summary")

    def _area_codes(kind, geom):
        """表内 kind 返回符号链；未映射返回 None 并登记未决。"""
        if kind in _SKIP_KINDS:
            return None
        codes = AREA_CODES.get(kind)
        if codes is not None:
            return codes
        if _summary_in is not None:
            return None
        rec = _unresolved.setdefault(kind, [0, 0.0])
        try:
            # v6.66 item6：回退累计同图框裁剪口径（与
            # summarize_unresolved(frame_poly=frame) 一致）
            _ca = float(geom.intersection(frame).area)
        except Exception:
            _ca = 0.0
        if _ca >= 1.0:
            rec[0] += 1
            rec[1] += _ca
        return None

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
        _ccodes = _area_codes(kind, poly)
        if _ccodes is None:
            continue
        add_area(cat, f"canopy:{kind}", poly, _ccodes)
    # 2) OSM 面：405 先行（渲染在冠层之下的背景面），其余随后
    # 导出从渲染口径（v6.40，Camosun 复拆 §3）：渲染时林地
    # 405 白只是底子、有效等级由冠层定级面给出；.omap 若整
    # 面导 405，编辑器里 bog 会读成全白可奔跑——林地面先
    # 按冠层并集裁掉已被定级覆盖的部分，405 只留残余。
    _canopy_u = None
    try:
        if ctx.get("canopy"):
            # 无效冠层面不得毒死并集（整集失败＝405 整面
            # 导出冒充可跑）：修复口径同 paved_fusion。
            import paved_fusion as _pf_cu
            _canopy_u = _pf_cu._union(
                [p for _k, p in ctx["canopy"]])
    except Exception:
        _canopy_u = None
    _forest_clipped = 0
    # item7 融合出口：铺装身份面（paved/paved_trees）
    # 不逐对象导出（501 带边逐对象＝内部接缝黑线，
    # QE 实测 125.8 m），收集后并合成连通分量对象
    # 导出，与 PNG 可见铺装同一身份口径（paved_fusion）。
    _paved_collect = []
    _paved_trees_collect = []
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
                        _wcodes = _area_codes(kind, rq)
                        if _wcodes is None:
                            continue
                        add_area(f"area:{kind}", f"area:{kind}", rq,
                                 _wcodes)
                continue
            if kind == "veg_pending":
                # 待勘浅蓝（定案判级链移植）：工作图专用
                # 类，ISSprOM 无对应符号——不导（不许走
                # AREA_CODES 兜底冒充 401 草坪），注记在册。
                if "veg_pending" not in _noted:
                    _noted.add("veg_pending")
                    notes_fb.append(
                        "area:veg_pending：待勘浅蓝为工作图"
                        "专用类，ISSprOM 无对应符号，.omap "
                        "不导（不兜底成 401）")
                continue
            if kind == "construction":
                # 施工面（第十四轮）：709 赛事临时符号退
                # 出常设底图，图面按底层地面（开敞裸地）
                # 落图；.omap 同口径不导 709 对象（旧值
                # ["709","520"] 废止），施工状态只登记
                # 实勘包附注。
                if "construction" not in _noted:
                    _noted.add("construction")
                    notes_fb.append(
                        "area:construction：施工面已撤 709、"
                        "按底层地面落图，.omap 不导（第十"
                        "四轮）")
                continue
            if kind == "paved_trees":
                _paved_trees_collect.append(poly)
                continue
            if kind == "paved":
                _paved_collect.append(poly)
                continue
            _codes = _area_codes(kind, poly)
            if _codes is None:
                continue
            if kind == "residential" and style == "sprint":
                _codes = ["520"]  # 短距离住宅地 = 禁入（v6.33）
            add_area(f"area:{kind}", f"area:{kind}", poly, _codes)
            if kind == "garden":
                # 花园 520 边界线（v6.63，论坛候选 #6）：
                # ISSprOM 520 面始终由 ≥0.1 mm 黑边线
                # delineate；符号集的 520.1 即该边界线
                # （面符号 520 本身无边）。_bed_edge 例外
                # 只管园内床面，不动。
                for _gp in _clip(poly, frame):
                    add_line("area:garden:520.1",
                             "area:garden:520.1",
                             list(_gp.exterior.coords), ["520.1"])
    # 2b) 铺装系统并合导出（item7）：连通分量成对象，
    # 内部接缝归零；可见铺装并集（同 PNG 口径）供下方
    # road_pieces 切分。停车岛仍独立对象（岛缘身份
    # 豁免接缝，见 9c 与融合账注记）。
    _plane_vis_o = None
    _fusion_note = None
    try:
        import paved_fusion as _pf_o
        import road_standard as _rs_o
        _vis_o = _pf_o.visible_paved(ctx["areas"],
                                     ctx.get("canopy"))
        _plane_vis_o = _vis_o["plane_vis"]
        # NC-6（item15）：paved_trees 连通分量达 501.3
        # 门槛（2.2 mm/6.25 mm²，§4.5-501.3）导出
        # 501.3（符号自带白孔点屏，PNG dot501 同义）；
        # 未达者是普通铺装，并入 501 并合（条文出口
        # 「更小者改 501」），接缝仍归零。501.3 与
        # 501 的共同边界是真符号界，不计内部接缝。
        _trees_5013 = []
        _trees_small = []
        for _tc in _pf_o.merged_components(
                _paved_trees_collect):
            if _rs_o.meets_5013(_tc, scale):
                _trees_5013.append(_tc)
            else:
                _trees_small.append(_tc)
        # 可见铺装口径（与 PNG 同一 plane_vis）：被非铺装
        # 地面覆盖的铺装只是衬底，整面导出会把裁定草坪
        # 下的平台分量读成整片 501（v6.66 验收 T01：
        # 113.7 m² 分量整面导出、401 覆盖归零）。501
        # 对象＝plane_vis 连通分量扣 501.3 分量；plane_vis
        # 缺席时回退原始并合（融合注记随之明示口径）。
        if _plane_vis_o is not None:
            _vis_paved = _plane_vis_o
            for _tc in _trees_5013:
                try:
                    _vis_paved = _vis_paved.difference(
                        _pf_o._valid_geom(_tc))
                except Exception:
                    pass
            _merged_paved = _pf_o.merged_components(
                [_vis_paved])
        else:
            _merged_paved = _pf_o.merged_components(
                _paved_collect + _trees_small)
        for _mp in _merged_paved:
            add_area("area:paved", "area:paved", _mp,
                     ["501"])
        for _mp in _trees_5013:
            add_area("area:paved_trees",
                     "area:paved_trees:501.3", _mp,
                     ["501.3", "501"])
        _seam_o = _pf_o.seam_length(_merged_paved)
        _fusion_note = (
            f"融合出口：铺装面 "
            f"{len(_paved_collect) + len(_paved_trees_collect)}"
            f" 个并合为 {len(_merged_paved)} 个 501 对象"
            f"＋{len(_trees_5013)} 个 501.3 对象（达门槛"
            f"散树铺装，NC-6）、内部接缝 {_seam_o:.1f} m"
            "（门 ≤0.5）")
        if _seam_o > _pf_o.SEAM_WARN_M:
            _fusion_note += " ⚠ 超限"
    except Exception as _pfo_e:
        _merged_paved = []
        for _pp in _paved_collect + _paved_trees_collect:
            add_area("area:paved", "area:paved", _pp,
                     ["501"])
        _fusion_note = (f"融合出口：⚠ 并合失败"
                        f"（{_pfo_e}），铺装逐对象导出")
    if _fusion_note:
        notes_fb.append(_fusion_note)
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
    # 绘制几何优先（engine-landing 第五轮，任务 4a）：
    # road_pieces 在场时道路对象逐 piece 出（几何与图
    # 面一致）；记录级导出仅作旧口径回退。
    _road_pieces = ctx.get("road_pieces")
    if _road_pieces:
        # item7：road_pieces 按可见铺装切分后导出，与
        # PNG 同几何——面内段由铺装面承载，不再以带边
        # 足迹线（501.19/505.2）压进平面；衬底覆盖段
        # plane_vis 已扣覆盖自动保留（穿越通路）；532
        # 台阶与路廊身份豁免整段保留。
        _split_removed_m = 0.0
        _split_pieces = 0
        _exempt_pieces = 0
        for _rp in _road_pieces:
            _sym, _coords = _rp[0], _rp[1]
            _corr_o = bool(_rp[2]) if len(_rp) > 2 else False
            codes = SYMBOL_CODES[style].get(
                _sym, road_codes.get(3))
            # NC-5（item15）：501 带按交通档选足迹线
            # （重 501.19/轻 501.9，与 PNG 两档同判据；
            # 旧口径一律 501.19＝全图重交通）。第四元
            # highway 缺失（旧调用）维持旧链。
            if style == "sprint" and _sym == "501" \
                    and len(_rp) > 3 and _rp[3]:
                import road_standard as _rs_rp
                codes = _rs_rp.omap_501_codes(_rp[3])
            if _plane_vis_o is not None and _sym != "532" \
                    and not _corr_o:
                try:
                    import paved_fusion as _pf_o2
                    from shapely.geometry import \
                        LineString as _LS_o
                    _before_m = _LS_o(_coords).length
                    _parts_o = _pf_o2.split_coords_outside(
                        _coords, _plane_vis_o)
                    _after_m = sum(
                        _LS_o(_qp).length for _qp in _parts_o
                        if len(_qp) >= 2)
                    if _before_m - _after_m > 0.1:
                        _split_pieces += 1
                        _split_removed_m += \
                            _before_m - _after_m
                    for _qp in _parts_o:
                        add_line(f"road:{_sym}",
                                 f"road:{_sym}", _qp, codes)
                    continue
                except Exception:
                    pass
            if _corr_o:
                _exempt_pieces += 1
            add_line(f"road:{_sym}", f"road:{_sym}",
                     _coords, codes)
        notes_fb.append(
            f"融合出口：road_pieces 切分 {_split_pieces} 段、"
            f"面内足迹线去 {_split_removed_m:.0f} m；"
            f"路廊豁免 {_exempt_pieces} 段整段保留")
    for _ri, ((hw, coords), lv) in enumerate(
            zip(ctx["roads"], levels) if not _road_pieces
            else []):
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
    # 9b) 平台台沿线（第七轮口径修订）：ISSprOM 501.1
    # 台阶/铺装边缘——平台区台阶缝、铺装边缘与 LAS 台沿
    # 线一律 501.1，不得用 105.2（常设回归项）。
    for coords in ctx.get("platform_edges") or []:
        add_line("platform_edge", "platform_edge", coords,
                 ["501.1"])
    # 9c) 停车场分隔带岛体（Lijian 2026-11-27 澄清）：
    # 铺装平面条带以 501 面对象导出，与图面同几何；
    # 不填绿、不作 520。
    for poly in ctx.get("parking_islands") or []:
        add_area("parking_island", "parking_island", poly,
                 ["501"])
    # 9d) 停车场分隔带行边线（第十一轮）：与 PNG 同一份
    # parking_detail 几何——分隔带行导出为中线 ±0.85 m
    # 双边线（与 draw_map 同公式）；符号 ISSprOM 501.1，
    # tag parking_row_edge，计数口径与 platform_edge 分开。
    # 排线（parking_tick）第十四轮全删（Lijian 2026-11-29
    # 裁定：地上漆的停车位线、非实体地物，PNG 与 OMAP
    # 均不画/不导出；此前「项目表达选择」口径废止）。
    _pd9 = ctx.get("parking_detail") or {}

    def _in_frame9(_x, _y):
        return -ctx["half_w"] <= _x <= ctx["half_w"] \
            and -ctx["half_h"] <= _y <= ctx["half_h"]
    import math as _math9
    for (_rx1, _ry1), (_rx2, _ry2) in _pd9.get("rows") or []:
        if not (_in_frame9(_rx1, _ry1) or _in_frame9(_rx2, _ry2)):
            continue
        _rdx, _rdy = _rx2 - _rx1, _ry2 - _ry1
        _rln = _math9.hypot(_rdx, _rdy)
        if _rln < 1e-6:
            continue
        _rnx, _rny = -_rdy / _rln * 0.85, _rdx / _rln * 0.85
        for _sgn in (1, -1):
            add_line("parking_row_edge", "parking_row_edge",
                     [(_rx1 + _sgn * _rnx, _ry1 + _sgn * _rny),
                      (_rx2 + _sgn * _rnx, _ry2 + _sgn * _rny)],
                     ["501.1"])
    # 10) 建筑（取渲染器同口径的可绘部分）
    # 第十四轮（多画自查 §6）：521 碎片门——可绘部分仍须
    # 过 ISSprOM 521 最小值（面积 ≥0.25 mm²＝4 m²、最小
    # 宽 ≥0.5 mm＝2 m）；贴真建筑的框边/退化碎片（实测
    # 8 件全不达标）不成对象。最小宽以最小旋转矩形短边计。
    import math as _math10
    from shapely.geometry import Polygon as _Pg10

    def _min_width10(_poly):
        try:
            _rr = _poly.minimum_rotated_rectangle
            if not isinstance(_rr, _Pg10) or _rr.is_empty:
                return 0.0
            _cs = list(_rr.exterior.coords)
            _sd = [_math10.dist(_cs[i], _cs[i + 1])
                   for i in range(4)]
            return min(_sd)
        except Exception:
            return 0.0

    _bld_sliver = 0
    import orienteering_map as _om
    for poly in ctx["buildings"]:
        bump("building", "pipeline")
        for cp in _clip(poly, frame):
            for dp in _om.building_draw_parts(cp)[0]:
                if dp is None or dp.is_empty \
                        or dp.area < 4.0 \
                        or _min_width10(dp) < 2.0:
                    _bld_sliver += 1
                    continue
                subs = _poly_subpaths(gr, proj, dp)
                if subs:
                    sid = pick(["521"], (4, 16), "building")
                    objects.append(_obj(sid, 1, subpaths=subs,
                                        tag="building"))
                    bump("building", "objects")
    if _bld_sliver:
        notes_fb.append(f"建筑碎片 {_bld_sliver} 个未达 521 最小"
                        "面积/最小宽，未导出（第十四轮 §6）")
    # 11) 点地物（图框外不导：渲染同样不画）
    # 第十四轮导出层清理（多画自查 §1/§5）：
    # ① 图案点（402 点屏白/绿点、501.3 铺装散树点屏）是
    #    面符号图案、不是点地物对象——图面照常点绘，
    #    OMAP 不成对象（旧版一律落 531 兜底、误挂 367 个）；
    # ② 灌木（bush）旧版不在 POINT_CODES、落 531 兜底
    #    （误挂 476 个）——本轮起按 418 绿点出口（图面本
    #    就按绿点绘，见 draw_map 灌木点）；
    # ③ 同点同符重复副本去重（531 组 96 个、417 组 40
    #    处实测）：同一点位只出一个对象。
    _pts_out = 0
    _pts_skip = 0
    _pts_pat = 0
    _pts_dup = 0
    _seen_pts = set()
    for x, y, kind in ctx["points"]:
        # v6.40：长椅/野餐桌图面不画（无 ISOM/ISSprOM 长椅符
        # 号，v6.38 口径），导出同步跳过——旧版写成 531 ×
        # 与图面不一致（QE 框实测 84 个）。
        if kind in ("bench", "picnic_table"):
            _pts_skip += 1
            continue
        if kind in ("dot402", "dot402w", "dot501"):
            _pts_pat += 1
            continue
        bump(f"point:{kind}", "pipeline")
        if not (-ctx["half_w"] <= x <= ctx["half_w"]
                and -ctx["half_h"] <= y <= ctx["half_h"]):
            _pts_out += 1
            continue
        conv = _convert(gr, proj, [(x, y)])
        if conv:
            _codes11 = ["418"] if kind == "bush" \
                else POINT_CODES.get(kind, ["531", "530"])
            sid = pick(_codes11, (1,), f"point:{kind}")
            _key11 = (round(float(x) * 5), round(float(y) * 5),
                      sid)
            if _key11 in _seen_pts:
                _pts_dup += 1
                continue
            _seen_pts.add(_key11)
            objects.append(_obj(sid, 0, point=conv[0],
                                tag=f"point:{kind}"))
            bump(f"point:{kind}", "objects")
    if _pts_pat:
        notes_fb.append(f"图案点 {_pts_pat} 个未导出（面符号"
                        "图案、非点对象，第十四轮 §1）")
    if _pts_dup:
        notes_fb.append(f"同点重复点对象 {_pts_dup} 个已去重"
                        "（第十四轮 §1/§5）")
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

    # 未决汇总定稿（v6.66 提前到组装前）：传入汇总时以该汇总
    # 为准（与 PNG 页脚同一份），否则用内部 _area_codes 累计；
    # 以下 notes 警告、侧车、统计三处共用这份定稿、数字同源。
    if _summary_in is not None:
        _unresolved = {k: [int(v.get("faces", 0)),
                           float(v.get("area_m2", 0.0))]
                       for k, v in _summary_in.items()}

    # ===== 组装文件 =====
    root = ET.Element(_q("map"), {"version": "9"})
    notes = ET.SubElement(root, _q("notes"))
    # 本体警告（v6.66，Claude 条件4 的 .omap 一半＋条件1）：
    # 未决区警告写进 notes 节点本身——只带 .omap 文件走的人
    # 也看得见，不再只有同名 .unresolved.json 侧车才有；
    # 总面数/总面积与页脚、侧车同数（总面积＝逐 kind 取整后
    # 求和，与侧车逐项相加一致），并注明面积为裁剪前管线
    # 面积口径。外国地判级提示同文进 notes（ctx 传入）。
    _notes_warn = ""
    if _unresolved:
        _uf = sum(int(_v[0]) for _v in _unresolved.values())
        _ua = round(sum(round(float(_v[1]), 1)
                        for _v in _unresolved.values()), 1)
        _udetail = "; ".join(
            f"{_k} {int(_unresolved[_k][0])} faces / "
            f"{round(float(_unresolved[_k][1]), 1)} m²"
            for _k in sorted(_unresolved))
        _notes_warn += (
            f" | WARNING Unresolved areas: {_uf} faces / "
            f"{_ua} m² pending verification - not exported "
            f"(no symbol ruling yet): {_udetail}. Areas are "
            f"pipeline areas before frame clipping; see "
            f".omap.unresolved.json sidecar.")
    _gnote = ctx.get("grading_anchor_note")
    if _gnote:
        _notes_warn += f" | WARNING {_gnote}"
    # v6.66 item14 交付门：fail 声明进 .omap notes 本体
    # （与页脚同文），编辑器里打开即见工作图口径。
    _dgate = ctx.get("delivery_gate_note")
    if _dgate:
        _notes_warn += f" | WARNING {_dgate}"
    # v6.66 item15：道路规范公告进 notes 本体（501 两档
    # ＋NC-3 已知偏离量，与日志/run.json 同文同数）。
    _rnote = ctx.get("road_standard_note")
    if _rnote:
        _notes_warn += " | " + _rnote.replace("\n", " | ")
    # GPT 对齐轮账进 notes 本体（provisional_405/406 候选/
    # 试运行阈值/错误分类审计，与日志/run.json 同数）。
    _anote = ctx.get("alignment_note")
    if _anote:
        _notes_warn += " | " + str(_anote).replace("\n", " | ")
    notes.text = (f"{ctx['title']} | Finch 定向地图生成器 {ENGINE_VERSION} .omap "
                  f"导出（单向桥，供 OpenOrienteering Mapper 精修）"
                  f" | 符号集 {SET_LABELS[key]} © OpenOrienteering "
                  f"Mapper 项目（GPLv3，见 omap_data/COPYING-"
                  f"GPLv3.txt） | Data: © OpenStreetMap contributors "
                  f"(ODbL) | 地物带 finch 标签标明来源类别"
                  + _notes_warn)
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
    # 未决汇总已在组装文件前定稿（v6.66，notes 警告与此处
    # 侧车／注记／统计共用同一份）。
    if _unresolved:
        # 未决报警（阶段二乙）：逐 kind 明示面数/面积，入导出
        # 日志（调用方打印 _fallbacks）＋统计＋侧车清单文件。
        _unres = {}
        for _k in sorted(_unresolved):
            _n, _a = _unresolved[_k]
            _unres[_k] = {"faces": _n, "area_m2": round(_a, 1)}
            notes_fb.append(
                f"area:{_k}：未映射 kind（AREA_CODES 无条目、"
                f"无符号裁定），{_n} 面／{_a:.1f} m² 未导出"
                f"——不兜底成 401，待 kind-mapping 裁定"
                f"（2026-12-03 阶段二乙）")
        stats["_unresolved_kinds"] = _unres
        try:
            import json as _json
            with open(str(out_path) + ".unresolved.json", "w",
                      encoding="utf-8") as _f:
                _json.dump(_unres, _f, ensure_ascii=False,
                           indent=1)
        except Exception as _e6s:
            print(f"警告：.unresolved.json 写出失败 {_e6s!r}", file=__import__("sys").stderr)
    if not _unresolved:  # fix6 clear stale sidecar
        try:
            import os as _os6
            _up=str(out_path)+".unresolved.json"
            if _os6.path.exists(_up): _os6.remove(_up)
        except Exception as _e6c:
            print(f"警告：旧 .unresolved.json 清理失败 {_e6c!r}", file=__import__("sys").stderr)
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
