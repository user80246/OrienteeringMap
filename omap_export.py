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

待勘/未决浅蓝（2026-12-23 评审阻断项修复）：veg_pending、
forest_provisional、forest_unknown、garden_unconfirmed 四类
不再「不导」——进 .omap 的**自定义工作符号 X901**（组合符号：
浅蓝实填＋蓝色虚线边；code 以 X 开头、name 明示 working /
non-ISSprOM，绝不冒充 405/401/520 等标准符号）。浅蓝填色是
全图最低颜色优先级（priority 最大、排在全部标准色之下），
对象也排在对象表最前：已确认基底（草坪/绿级/铺装/橄榄等）
在 OOM 渲染时压在浅蓝之上，浅蓝不得覆盖正确基底；虚线边
只作待勘范围定位、不遮基底身份。每对象带 tags 字段
confirmed_class（恒空——未确认不许写已确认类）/
candidate_class（forest_provisional=405、garden_unconfirmed
=520、其余空）/pending_reason（reason code，非空）/
render_class（PNG 呈现 kind）/export_status
（exported_working_symbol）及 kind/object_id/source 溯源。
导出后 audit_pending_omap_export() 回读生成的 .omap XML
对账：对象数/唯一面积 vs 输入台账（pending_ledger）、字段
完整性、provisional 不冒充 confirmed、与已确认基底的重叠
面积（几何互斥切分是上游 exclusive partition 的职责，
导出层不改几何，但审计必须能发现重叠并报告）。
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
    # 标准符号冒充；PNG 端按待核查色（veg_pending 同色）呈现，
    # .omap 端进自定义工作符号 X901（candidate_class=520、
    # confirmed_class 空，见 PENDING_KINDS）。
    # forest_unknown 故意不入表：身份＝林地但无密度/通行性
    # 证据，405 是「典型开敞可跑林」的肯定语义、不许充未知
    # （B-11／ISSprOM 405 条文），401 冒充草坪更错——保持
    # 未决分类，.omap 端进工作符号 X901（不冒充任何标准类）。
    # veg_pending / forest_provisional 同理不入本表：本表只收
    # 已确认身份→标准符号映射；四类 pending 由 pending 通道
    # 单独导出 X901，绝不经本表兜底成 401/405。
}
# v6.62：容器型用地（大学/学校/医院 campus）无面符号——刻意
# 不导出，且不进未决报警通道（未决通道只收「符号裁定待定」
# 的 kind，如 green_ground；campus 是已定案的容器，白底、
# 无符号）。模块级定义：export_omap 内的 _area_codes 与
# summarize_unresolved 共用同一集合（v6.64 页脚警告）。
_SKIP_KINDS = {"campus"}

# ---------- 待勘/未决浅蓝工作符号（2026-12-23） ----------
# 四类 pending/provisional 的 .omap 出口：自定义工作符号
# X901。code 以 X 开头与全部 ISOM/ISSprOM 数字编号不重叠
# （三套符号集实查无非数字 code），name 明示 working /
# non-ISSprOM——编辑器里一眼可辨不是标准符号、不冒充已
# 确认类。X901.1＝浅蓝填（隐藏子符号）、X901.2＝蓝色虚线
# 边（隐藏子符号），组合方式同官方 301（combined_symbol
# parts 引用子符号 id）。
PENDING_KINDS = ("veg_pending", "forest_provisional",
                 "forest_unknown", "garden_unconfirmed")
PENDING_WORKING_CODE = "X901"
PENDING_EXPORT_STATUS = "exported_working_symbol"
# PNG 浅蓝 #CFE8F7 的 CMYK 近似（与图面同色，工作色非
# ISSprOM 色板色）。
_PENDING_FILL_CMYK = ("0.162", "0.061", "0", "0.031")
# 每类默认字段。confirmed_class 恒空：pending 的定义就是
# 未确认，任何上游 meta 都不许把它写成已确认类（防
# provisional 冒充 confirmed 的结构性守卫，不靠自觉）。
# candidate_class 只写有明确候选语义者：forest_provisional
# 候选 405（速度/CHM/OSM 推断不构成确认，Lijian 2026-12-21
# 裁定）、garden_unconfirmed 候选 520（确认是花园才成立）；
# veg_pending/forest_unknown 无单一候选、留空，不猜。
_PENDING_DEFAULTS = {
    "veg_pending": {
        "candidate_class": "",
        "pending_reason": "understorey_runnability_unverified",
    },
    "forest_provisional": {
        "candidate_class": "405",
        "pending_reason": "provisional_405_not_confirmed",
    },
    "forest_unknown": {
        "candidate_class": "",
        "pending_reason":
            "forest_identity_without_runnability_evidence",
    },
    "garden_unconfirmed": {
        "candidate_class": "520",
        "pending_reason": "garden_identity_unconfirmed",
    },
}


def _pending_fields(kind, override=None):
    """一面 pending 的导出字段（tags 落点）。

    override（上游 per-object meta，可选）只许细化
    pending_reason / render_class；confirmed_class 强制空、
    forest_provisional 的 candidate_class 强制 405——这两条
    是防冒充守卫，不接受覆盖。pending_reason 覆盖为空串时
    回退默认（reason code 非空是审计硬项）。
    """
    d = _PENDING_DEFAULTS[kind]
    ov = override or {}
    reason = str(ov.get("pending_reason") or "").strip() \
        or d["pending_reason"]
    cand = d["candidate_class"]
    if kind != "forest_provisional" \
            and ov.get("candidate_class") is not None:
        cand = str(ov["candidate_class"]).strip()
    return {
        "confirmed_class": "",
        "candidate_class": cand,
        "pending_reason": reason,
        "render_class": str(ov.get("render_class") or kind),
        "export_status": PENDING_EXPORT_STATUS,
    }


def pending_ledger(areas, canopy, frame_poly=None,
                   pending_meta=None):
    """pending 输入台账：areas+canopy 中四类 pending 面逐面
    登记（导出与审计共用同一份，数量/面积对账的输入侧）。

    每条记录：object_id（source:index:kind，与
    ground_identity.gate_metrics 的 _oid 同格式）、source、
    source_index、kind、geom（图框裁剪后几何，frame_poly
    缺省时为原几何）、parts（裁剪后逐 Polygon，导出逐 part
    成对象）、input_area_m2（裁剪前）、clipped_area_m2、
    expected_objects（=len(parts)；图框外整面为 0 并记
    dropped_outside_frame）、五字段（见 _pending_fields）。
    pending_meta 可选：{object_id 或 (source, index) 或
    kind: {pending_reason/render_class/candidate_class}}，
    上游有 per-object reason 时经此细化；缺省用类默认
    reason code。纯计算，不写盘。
    """
    meta = pending_meta or {}
    records = []
    for source, faces in (("canopy", canopy), ("areas", areas)):
        for i, face in enumerate(faces or []):
            kind, poly = face[0], face[1]
            if kind not in PENDING_KINDS:
                continue
            oid = f"{source}:{i}:{kind}"
            ov = meta.get(oid) or meta.get((source, i)) \
                or meta.get(kind) or {}
            try:
                in_area = float(poly.area) \
                    if poly is not None else 0.0
            except Exception:
                in_area = 0.0
            if frame_poly is not None and poly is not None:
                parts = _clip(poly, frame_poly)
            else:
                parts = _parts(poly)
            # 退化碎片（原生坐标取整后成2点环，QE实测7个）
            # 不导出：面积<0.5m2的part丢弃并记账，审计回读
            # 不再因退化几何失败，唯一面积差在容差内。
            _deg=[q for q in parts if q is None or q.is_empty or q.area<0.5]
            parts=[q for q in parts if q is not None and not q.is_empty and q.area>=0.5]
            clipped = _union_geoms(parts)
            rec = {
                "object_id": oid, "source": source,
                "source_index": i, "kind": kind,
                "geom": clipped, "parts": parts,
                "input_area_m2": round(in_area, 1),
                "clipped_area_m2": round(
                    float(clipped.area) if clipped else 0.0, 1),
                "expected_objects": len(parts),
                "dropped_outside_frame": len(parts) == 0,
                "dropped_degenerate_parts": len(_deg),
            }
            rec.update(_pending_fields(kind, ov))
            records.append(rec)
    return records


def _union_geoms(geoms):
    """几何并集（唯一面积口径）；空/全无效返回 None。"""
    gs = [g for g in (geoms or [])
          if g is not None and not g.is_empty]
    if not gs:
        return None
    try:
        from shapely.ops import unary_union
        u = unary_union(gs)
    except Exception:
        try:
            from shapely.ops import unary_union
            u = unary_union([g.buffer(0) for g in gs])
        except Exception:
            return None
    return None if u is None or u.is_empty else u


def _pending_symbol_ids(symbols_el):
    """工作符号三件套的 id：现有符号 max id 之后顺排
    （fill, boundary, combined）。id 只在单份文件内有效，
    不硬编码——符号集换版自动跟随。"""
    ids = [int(s.get("id")) for s in symbols_el.findall(_q("symbol"))
           if (s.get("id") or "").lstrip("-").isdigit()]
    base = (max(ids) + 1) if ids else 0
    return base, base + 1, base + 2


def _inject_pending_symbol(colors_el, symbols_el, ids):
    """把浅蓝工作色＋X901 三件套注入（副本）颜色表/符号表。

    填色 priority＝现有最大 priority+1（OOM 颜色优先级数值
    越小越靠上：紫色线路 0 在最上、黄/绿面色在下）——浅蓝
    排在全部标准色之下，已确认基底渲染时压住浅蓝，浅蓝
    不得覆盖正确基底。虚线边借用符号集既有「Blue 70%」
    （无此色时回退任一 Blue 色、再回退浅蓝填色本身），只
    定位待勘范围。返回 info dict（审计/统计用）。
    """
    fill_id, line_id, comb_id = ids
    prios = [int(c.get("priority"))
             for c in colors_el.findall(_q("color"))]
    fill_prio = (max(prios) + 1) if prios else 0
    c_el = ET.SubElement(colors_el, _q("color"), {
        "priority": str(fill_prio),
        "name": "Finch pending pale blue "
                "(working colour, non-ISSprOM)",
        "c": _PENDING_FILL_CMYK[0], "m": _PENDING_FILL_CMYK[1],
        "y": _PENDING_FILL_CMYK[2], "k": _PENDING_FILL_CMYK[3],
        "opacity": "1"})
    colors_el.set("count",
                  str(len(colors_el.findall(_q("color")))))
    line_prio = fill_prio
    for c in colors_el.findall(_q("color")):
        if c.get("name") == "Blue 70%":
            line_prio = int(c.get("priority"))
            break
    else:
        for c in colors_el.findall(_q("color")):
            if "Blue" in (c.get("name") or "") \
                    and int(c.get("priority")) != fill_prio:
                line_prio = int(c.get("priority"))
                break
    fill = ET.SubElement(symbols_el, _q("symbol"), {
        "type": "4", "id": str(fill_id),
        "code": PENDING_WORKING_CODE + ".1",
        "name": "Pending verification fill "
                "(Finch working symbol, non-ISSprOM)",
        "is_hidden": "true"})
    ET.SubElement(fill, _q("area_symbol"), {
        "inner_color": str(fill_prio), "min_area": "0",
        "patterns": "0"})
    line = ET.SubElement(symbols_el, _q("symbol"), {
        "type": "2", "id": str(line_id),
        "code": PENDING_WORKING_CODE + ".2",
        "name": "Pending verification boundary "
                "(Finch working symbol, non-ISSprOM)",
        "is_hidden": "true"})
    ET.SubElement(line, _q("line_symbol"), {
        "color": str(line_prio), "line_width": "120",
        "minimum_length": "0", "join_style": "1",
        "cap_style": "0", "start_offset": "0",
        "end_offset": "0", "segment_length": "4000",
        "end_length": "0", "show_at_least_one_symbol": "true",
        "minimum_mid_symbol_count": "0",
        "minimum_mid_symbol_count_when_closed": "0",
        "dash_length": "1200", "break_length": "600",
        "dashes_in_group": "1", "in_group_break_length": "500",
        "mid_symbols_per_spot": "1", "mid_symbol_distance": "0"})
    comb = ET.SubElement(symbols_el, _q("symbol"), {
        "type": "16", "id": str(comb_id),
        "code": PENDING_WORKING_CODE,
        "name": "Pending verification "
                "(Finch working symbol, non-ISSprOM)"})
    cs = ET.SubElement(comb, _q("combined_symbol"),
                       {"parts": "2"})
    ET.SubElement(cs, _q("part"), {"symbol": str(fill_id)})
    ET.SubElement(cs, _q("part"), {"symbol": str(line_id)})
    if symbols_el.get("count") is not None:
        symbols_el.set(
            "count",
            str(len(symbols_el.findall(_q("symbol")))))
    return {"code": PENDING_WORKING_CODE,
            "symbol_id": comb_id, "fill_symbol_id": fill_id,
            "boundary_symbol_id": line_id,
            "fill_color_priority": fill_prio,
            "boundary_color_priority": line_prio}


def _omap_object_polys(obj_el):
    """一个 .omap 面对象的 coords → shapely 几何（原生单位
    1/1000 mm 帧）。子路径以 flags=18 收尾（_encode_coords
    约定）：首子路径外环、其余孔洞。解析失败返回 None。"""
    from shapely.geometry import Polygon as _Poly
    coords_el = obj_el.find(_q("coords"))
    if coords_el is None or not (coords_el.text or "").strip():
        return None
    rings, ring = [], []
    for tok in coords_el.text.split(";"):
        p = tok.split()
        if len(p) < 2:
            continue
        ring.append((float(p[0]), float(p[1])))
        if len(p) >= 3:            # flags：子路径收尾
            if len(ring) >= 3:
                rings.append(ring)
            ring = []
    if ring and len(ring) >= 3:
        rings.append(ring)
    if not rings:
        return None
    try:
        poly = _Poly(rings[0], holes=rings[1:])
        if not poly.is_valid:
            poly = poly.buffer(0)
        return None if poly.is_empty else poly
    except Exception:
        return None


def audit_pending_omap_export(omap_path, ledger=None,
                              base_geoms=None,
                              unresolved_summary=None):
    """浅蓝导出审计：回读生成的 .omap XML 校验（不信导出
    时的内存状态，文件里有什么就审什么）。

    硬项（failures，ok=False）：工作符号 X901 缺失/冒充
    标准编号/填色不是最低颜色优先级；pending 对象符号
    不是 X901；五字段缺失、pending_reason 空、
    confirmed_class 非空（provisional 冒充 confirmed）、
    forest_provisional 的 candidate_class 不是 405、
    export_status 不符；对象数与台账 expected_objects
    （逐 object_id 及逐 kind）不符；导出唯一面积（XML
    坐标回算，georef 比例尺/格网因子换算）与台账裁剪
    唯一面积差超容差 max(2 m², 1.5%)（容差吸收原生坐标
    量化与管线帧↔UTM 面积比差——Projector ky 近似使
    温哥华纬度系统差约 +0.7%、高纬更大；漏面/多面由
    对象数逐 object_id 对账抓，不靠面积容差）。
    报告项（warnings，不翻 ok）：与 unresolved_summary
    的面数/面积差（汇总为 exclusive-union 台账口径、与
    导出唯一面积本可不同，差值明示不隐藏）；与已确认
    基底的重叠面积 base_overlap_m2（base_geoms＝已确认
    基底面几何，管线帧；几何互斥切分是上游 exclusive
    partition 职责，导出层不改几何，但重叠必须被发现
    并报告，>1 m² 记 warning）。
    ledger 缺省时只审文件内自洽（符号/字段），数量面积
    无对账对象、明示 ledger_reconciled=False。
    返回纯 dict（可 JSON 化，无几何对象）。
    """
    failures, warnings = [], []
    root = ET.parse(str(omap_path)).getroot()
    symbols = {}
    for s in root.iter(_q("symbol")):
        if s.get("id") is not None:
            symbols[s.get("id")] = s
    code_of = {sid: (s.get("code") or "")
               for sid, s in symbols.items()}
    colors = root.find(_q("colors"))
    prios = [int(c.get("priority"))
             for c in colors.findall(_q("color"))] \
        if colors is not None else []
    geo_el = root.find(_q("georeferencing"))
    scale = float(geo_el.get("scale")) if geo_el is not None \
        and geo_el.get("scale") else 4000.0
    gsf = float(geo_el.get("grid_scale_factor") or 1.0) \
        if geo_el is not None else 1.0
    # 原生单位→地面米：1 原生＝0.001 mm 纸面，纸面 mm 地面
    # 米数＝grid_factor×scale/1000（_Georef 同式）。
    m_per_native = gsf * scale / 1_000_000.0
    area_factor = m_per_native ** 2

    work = [s for s in symbols.values()
            if (s.get("code") or "") == PENDING_WORKING_CODE]
    sym_info = None
    if work:
        s = work[0]
        name = s.get("name") or ""
        if "working" not in name or "non-" not in name:
            failures.append(
                f"工作符号 {PENDING_WORKING_CODE} name 未明示 "
                f"working/non-ISSprOM：{name!r}")
        fill_prio = None
        comb = s.find(_q("combined_symbol"))
        if comb is None:
            failures.append(
                f"工作符号 {PENDING_WORKING_CODE} 不是组合符号")
        else:
            for part in comb.findall(_q("part")):
                ps = symbols.get(part.get("symbol"))
                if ps is None:
                    failures.append(
                        "工作符号子符号引用悬空："
                        f"{part.get('symbol')}")
                    continue
                a = ps.find(_q("area_symbol"))
                if a is not None and a.get("inner_color") \
                        not in (None, "-1"):
                    fill_prio = int(a.get("inner_color"))
        if fill_prio is None:
            failures.append("工作符号无浅蓝填色子符号")
        elif prios and fill_prio != max(prios):
            failures.append(
                f"浅蓝填色 priority {fill_prio} 不是最低"
                f"（最大 {max(prios)}）：会覆盖已确认基底")
        sym_info = {"code": PENDING_WORKING_CODE,
                    "symbol_id": int(s.get("id")),
                    "name": name,
                    "fill_color_priority": fill_prio,
                    "max_color_priority":
                        max(prios) if prios else None}

    # 只审 map part 的对象：符号定义内部也有 <object> 元素
    # （mid-symbol/图案元素），不得混入对象计数。
    _obj_els = []
    for _objs_el in root.iter(_q("objects")):
        _obj_els += _objs_el.findall(_q("object"))
    if not _obj_els:
        _obj_els = list(root.iter(_q("object")))
    objs = []
    for o in _obj_els:
        tags = {}
        t_el = o.find(_q("tags"))
        if t_el is not None:
            for t in t_el.findall(_q("t")):
                tags[t.get("k")] = t.text
        if code_of.get(o.get("symbol")) \
                == PENDING_WORKING_CODE \
                or tags.get("export_status") \
                == PENDING_EXPORT_STATUS:
            objs.append((o, tags))

    by_kind, polys_by_kind, count_by_oid = {}, {}, {}
    for o, tags in objs:
        kind = tags.get("kind") or ""
        oid = tags.get("object_id") or ""
        count_by_oid[oid] = count_by_oid.get(oid, 0) + 1
        if code_of.get(o.get("symbol")) != PENDING_WORKING_CODE:
            failures.append(
                f"pending 对象 {oid or '?'} 符号不是 "
                f"{PENDING_WORKING_CODE}（实际 "
                f"{code_of.get(o.get('symbol'))!r}）：冒充"
                "标准符号")
        if kind not in PENDING_KINDS:
            failures.append(
                f"pending 对象 {oid or '?'} kind 不在四类内："
                f"{kind!r}")
        for f in ("confirmed_class", "candidate_class",
                  "pending_reason", "render_class",
                  "export_status"):
            if f not in tags:
                failures.append(
                    f"pending 对象 {oid or '?'} 缺字段 {f}")
        if not (tags.get("pending_reason") or "").strip():
            failures.append(
                f"pending 对象 {oid or '?'} pending_reason 空")
        if (tags.get("confirmed_class") or "").strip():
            failures.append(
                f"pending 对象 {oid or '?'} confirmed_class="
                f"{tags.get('confirmed_class')!r} 非空："
                "未确认冒充已确认")
        if kind == "forest_provisional" \
                and (tags.get("candidate_class") or "") != "405":
            failures.append(
                f"forest_provisional 对象 {oid} "
                f"candidate_class="
                f"{tags.get('candidate_class')!r}，应为 405")
        if tags.get("export_status") != PENDING_EXPORT_STATUS:
            failures.append(
                f"pending 对象 {oid or '?'} export_status="
                f"{tags.get('export_status')!r}")
        if not (tags.get("render_class") or "").strip():
            failures.append(
                f"pending 对象 {oid or '?'} render_class 空")
        poly = _omap_object_polys(o)
        if poly is None:
            failures.append(
                f"pending 对象 {oid or '?'} 几何回读失败")
        else:
            polys_by_kind.setdefault(kind, []).append(poly)
        by_kind.setdefault(kind, {"objects": 0})
        by_kind[kind]["objects"] += 1
    total_polys = [p for ps in polys_by_kind.values()
                   for p in ps]
    total_u = _union_geoms(total_polys)
    unique_m2 = round(float(total_u.area) * area_factor, 1) \
        if total_u else 0.0
    for kind, rec in by_kind.items():
        u = _union_geoms(polys_by_kind.get(kind))
        rec["unique_area_m2"] = round(
            float(u.area) * area_factor, 1) if u else 0.0

    ledger_info = None
    if ledger is not None:
        exp_by_kind, exp_by_oid = {}, {}
        for rec in ledger:
            exp_by_kind[rec["kind"]] = \
                exp_by_kind.get(rec["kind"], 0) \
                + rec["expected_objects"]
            exp_by_oid[rec["object_id"]] = \
                rec["expected_objects"]
        for oid, exp in sorted(exp_by_oid.items()):
            got = count_by_oid.get(oid, 0)
            if got != exp:
                failures.append(
                    f"台账对账：{oid} 期望 {exp} 对象，"
                    f".omap 回读 {got}")
        for oid in sorted(count_by_oid):
            if oid not in exp_by_oid:
                failures.append(
                    f"台账对账：.omap 有台账外 pending 对象 "
                    f"{oid} ×{count_by_oid[oid]}")
        led_by_kind = {}
        for kind in PENDING_KINDS:
            recs = [r for r in ledger if r["kind"] == kind]
            if not recs:
                continue
            u = _union_geoms([r["geom"] for r in recs])
            led_area = round(float(u.area), 1) if u else 0.0
            got_area = by_kind.get(kind, {}).get(
                "unique_area_m2", 0.0)
            tol = max(2.0, 0.015 * led_area)
            if abs(got_area - led_area) > tol:
                failures.append(
                    f"台账对账：{kind} 唯一面积台账 "
                    f"{led_area} m² vs .omap 回读 "
                    f"{got_area} m²（容差 {tol:.1f}）")
            led_by_kind[kind] = {
                "faces": len(recs),
                "expected_objects": exp_by_kind.get(kind, 0),
                "clipped_unique_area_m2": led_area,
                "exported_unique_area_m2": got_area,
                "area_delta_m2": round(got_area - led_area, 1)}
        if any(r["expected_objects"] for r in ledger) \
                and not work:
            failures.append(
                "台账有 pending 面但 .omap 无工作符号 "
                f"{PENDING_WORKING_CODE}")
        ledger_info = {"faces": len(ledger),
                       "by_kind": led_by_kind}

    summary_delta = None
    if unresolved_summary is not None:
        summary_delta = {}
        for kind in PENDING_KINDS:
            recs = [r for r in (ledger or [])
                    if r["kind"] == kind]
            summ = unresolved_summary.get(kind)
            if not recs and not summ:
                continue
            u = _union_geoms([r["geom"] for r in recs])
            led_area = round(float(u.area), 1) if u else 0.0
            d = {"ledger_faces": len(recs),
                 "ledger_unique_area_m2": led_area,
                 "summary_faces":
                     int(summ.get("faces", 0)) if summ else None,
                 "summary_area_m2":
                     float(summ.get("area_m2", 0.0))
                     if summ else None}
            if summ is None and recs:
                warnings.append(
                    f"{kind} 已导出工作符号但未决汇总无此"
                    " kind（汇总缺失/旧口径），侧车与页脚"
                    "不含此项")
            elif summ is not None:
                d["faces_delta"] = d["ledger_faces"] \
                    - d["summary_faces"]
                d["area_delta_m2"] = round(
                    led_area - d["summary_area_m2"], 1)
                if abs(d["area_delta_m2"]) > max(
                        5.0, 0.05 * led_area):
                    warnings.append(
                        f"{kind} 台账唯一面积 {led_area} m² 与"
                        f"未决汇总 {d['summary_area_m2']} m² 差"
                        f" {d['area_delta_m2']} m²（汇总为 "
                        "exclusive-union 口径，差值明示）")
            summary_delta[kind] = d

    overlap_m2, overlap_by_kind = None, None
    if base_geoms is not None and ledger is not None:
        base_u = _union_geoms(list(base_geoms))
        pend_u = _union_geoms([r["geom"] for r in ledger])
        overlap_by_kind = {}
        if base_u is not None and pend_u is not None:
            try:
                overlap_m2 = round(
                    float(pend_u.intersection(base_u).area), 1)
            except Exception:
                overlap_m2 = None
            for kind in PENDING_KINDS:
                ku = _union_geoms(
                    [r["geom"] for r in ledger
                     if r["kind"] == kind])
                if ku is None:
                    continue
                try:
                    overlap_by_kind[kind] = round(
                        float(ku.intersection(base_u).area), 1)
                except Exception:
                    overlap_by_kind[kind] = None
        else:
            overlap_m2 = 0.0
        if overlap_m2 and overlap_m2 > 1.0:
            warnings.append(
                f"浅蓝与已确认基底重叠 {overlap_m2} m²"
                "（填色最低优先级不覆盖基底；几何互斥"
                "切分属上游 exclusive partition，须上游"
                "消除或实勘裁定）")

    return {
        "ok": not failures,
        "failures": failures, "warnings": warnings,
        "symbol": sym_info,
        "objects": len(objs),
        "by_kind": by_kind,
        "unique_area_m2": unique_m2,
        "ledger_reconciled": ledger is not None,
        "ledger": ledger_info,
        "summary_delta": summary_delta,
        "base_overlap_m2": overlap_m2,
        "base_overlap_by_kind": overlap_by_kind,
    }


def summarize_unresolved(areas, canopy, sea_fill, frame_poly=None):
    """未决 kind 汇总（v6.64 页脚警告，FOOTER-WARNING-DESIGN.md）。

    口径（v6.66 验收复核写明）：未决＝AREA_CODES 无标准
    符号裁定的 kind，逐面计数至导出时点仍存活的管线面。
    PNG 色板呈现不构成符号裁定——green_ground（#CDFABE
    植被地面呈现）、pitch_grass（401 地面色呈现）、
    garden_unconfirmed（待核查色呈现）均无 AREA_CODES
    条目，照计未决，页脚「pending verification」与侧车/
    notes 同数披露，不因图面有色而隐藏，也不把已裁定
    kind 计入。2026-12-23 起四类 pending（PENDING_KINDS）
    进 .omap 工作符号 X901，但分类上仍是未决——本表口径
    不变（页脚/侧车/notes 同数不破），导出状态由侧车
    export_status 字段与对象 tags 披露，不靠本表消失来
    「清零」未决。green_ground 面数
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
    sea_fill 分片的水面、area 面；其中 construction（已撤
    709、按底层地面落图）在 export_omap 里先于 _area_codes
    跳过（只注记、不计未决），此处同样跳过；veg_pending
    等四类 pending 计入未决（fix6 exclusive-union 口径），
    .omap 导出状态另见工作符号 X901 通道。返回
    {kind: {"faces": n,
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
        # construction 不计未决（按底层地面落图）；四类
        # pending 计入未决（与 fix6 口径一致，2026-12-23
        # 起 .omap 进工作符号 X901、分类仍未决）。
        if _kind == "construction":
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
    notes 节点，未决警告不再只存在于侧车。可选键
    pending_meta（per-object pending_reason 等细化，见
    pending_ledger）。四类 pending 进工作符号 X901（见
    模块头注），导出后回读审计入 stats["_pending_export"]
    与 stats["_pending_export_audit"]。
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
    # 图面与账面都不冒充任何符号。四类 pending 例外走
    # 工作符号 X901 通道（2026-12-23，见下），其余未映射
    # kind（green_ground/pitch_grass 等）维持不导＋报警。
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
    # 0) 待勘浅蓝工作符号 X901（2026-12-23）：对象排最前
    # ＋填色最低颜色优先级（组装时注入），已确认基底在
    # OOM 渲染时压在浅蓝之上。台账先行登记（pending_ledger
    # 与审计共用同一份），逐 part 成对象、五字段入 tags。
    # 几何不切分：与基底重叠由审计报告，上游 exclusive
    # partition 负责消除。
    _pending = pending_ledger(ctx["areas"], ctx["canopy"],
                              frame,
                              ctx.get("pending_meta"))
    _pend_ids = _pending_symbol_ids(symbols_src)
    _pend_objects = 0
    for _rec in _pending:
        bump(f"pending:{_rec['kind']}", "pipeline")
        for _part in _rec["parts"]:
            _subs = _poly_subpaths(gr, proj, _part)
            if not _subs:
                continue
            objects.append(_obj(
                _pend_ids[2], 1, subpaths=_subs,
                tag=f"pending:{_rec['kind']}",
                extra_tags={
                    "kind": _rec["kind"],
                    "object_id": _rec["object_id"],
                    "source": _rec["source"],
                    "source_index": _rec["source_index"],
                    "confirmed_class":
                        _rec["confirmed_class"],
                    "candidate_class":
                        _rec["candidate_class"],
                    "pending_reason":
                        _rec["pending_reason"],
                    "render_class": _rec["render_class"],
                    "export_status":
                        _rec["export_status"],
                    "working_symbol":
                        PENDING_WORKING_CODE,
                }))
            bump(f"pending:{_rec['kind']}", "objects")
            _pend_objects += 1
    if _pending:
        _pk = {}
        for _rec in _pending:
            _pk[_rec["kind"]] = _pk.get(_rec["kind"], 0) + 1
        notes_fb.append(
            "pending 浅蓝："
            + "、".join(f"{_k} {_pk[_k]} 面"
                        for _k in PENDING_KINDS if _k in _pk)
            + f" → 工作符号 {PENDING_WORKING_CODE}"
              "（自定义、非 ISSprOM/ISOM，填色最低颜色"
              "优先级不覆盖基底；confirmed_class 空、"
              "reason code 入对象 tags）")
    # 1) 林冠定级面（背景层；pending 已由 0) 导出，跳过
    # 防重复且不进未映射累计）
    for kind, poly in ctx["canopy"]:
        if kind in PENDING_KINDS:
            continue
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
            if kind in PENDING_KINDS:
                # 待勘浅蓝四类：已由 0) 工作符号 X901 通道
                # 导出（不走 AREA_CODES 兜底冒充 401/405），
                # 此处跳过防重复、不进未映射累计；分类仍
                # 未决，侧车/notes 以 export_status 披露。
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
    # 2026-12-23：侧车逐 kind 加 export_status——四类 pending
    # 已进工作符号 X901（exported_working_symbol），其余未决
    # 仍未导出（not_exported_no_symbol_ruling）；faces/area_m2
    # 口径不变，页脚-侧车同数不破。无汇总传入时内部累计不含
    # pending（已走 X901 通道），侧车 pending 项由台账补齐
    # （面数=台账面数、面积=裁剪唯一面积）。
    if _summary_in is not None:
        _unresolved = {k: [int(v.get("faces", 0)),
                           float(v.get("area_m2", 0.0))]
                       for k, v in _summary_in.items()}
    _sidecar = {}
    for _k, (_n, _a) in _unresolved.items():
        _sidecar[_k] = {
            "faces": int(_n), "area_m2": round(float(_a), 1),
            "export_status": PENDING_EXPORT_STATUS
            if _k in PENDING_KINDS
            else "not_exported_no_symbol_ruling"}
    if _summary_in is None:
        for _k in PENDING_KINDS:
            _recs = [r for r in _pending if r["kind"] == _k]
            if not _recs:
                continue
            _u = _union_geoms([r["geom"] for r in _recs])
            _sidecar[_k] = {
                "faces": len(_recs),
                "area_m2": round(float(_u.area), 1) if _u
                else 0.0,
                "export_status": PENDING_EXPORT_STATUS}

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
    _pend_sentence = (
        f"Pending kinds exported as Finch working symbol "
        f"{PENDING_WORKING_CODE} (custom, non-ISSprOM/ISOM; "
        f"{len(_pending)} faces / {_pend_objects} objects; "
        f"pale-blue fill at lowest colour priority so the "
        f"confirmed base paints over it; confirmed_class "
        f"empty, candidate_class/pending_reason in object "
        f"tags).") if _pend_objects else ""
    if _sidecar:
        _uf = sum(int(_v["faces"]) for _v in _sidecar.values())
        _ua = round(sum(round(float(_v["area_m2"]), 1)
                        for _v in _sidecar.values()), 1)
        _udetail = "; ".join(
            f"{_k} {int(_sidecar[_k]['faces'])} faces / "
            f"{round(float(_sidecar[_k]['area_m2']), 1)} m²"
            for _k in sorted(_sidecar))
        _other = [k for k in _sidecar
                  if k not in PENDING_KINDS]
        _notes_warn += (
            f" | WARNING Unresolved areas: {_uf} faces / "
            f"{_ua} m² pending verification: {_udetail}. "
            + (_pend_sentence + " " if _pend_sentence else "")
            + ("Other unresolved kinds not exported "
               "(no symbol ruling yet). " if _other else "")
            + "See .omap.unresolved.json sidecar for "
              "per-kind export_status.")
    elif _pend_sentence:
        # 汇总传入为空但确有 pending 导出：notes 本体仍须
        # 披露（侧车/页脚同数口径下侧车为空，审计会报
        # summary 缺失 warning）。
        _notes_warn += f" | WARNING {_pend_sentence}"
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
    _colors_out = copy.deepcopy(colors_src)
    _symbols_out = _clean_symbols(symbols_src)
    _pend_sym_info = None
    if _pend_objects:
        # 工作符号只在确有 pending 对象时注入：无 pending
        # 的导出与旧版逐字节同构（颜色/符号表不动）。
        _pend_sym_info = _inject_pending_symbol(
            _colors_out, _symbols_out, _pend_ids)
    root.append(_colors_out)
    barrier = ET.SubElement(root, _q("barrier"),
                            {"version": "6", "required": "0.6.0"})
    barrier.append(_symbols_out)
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
    # 侧车／注记／统计共用同一份；2026-12-23 侧车逐 kind
    # 带 export_status，pending 已导出工作符号、其余未导出）。
    if _sidecar:
        _unres = {k: _sidecar[k] for k in sorted(_sidecar)}
        for _k in sorted(_unres):
            _n = _unres[_k]["faces"]
            _a = _unres[_k]["area_m2"]
            if _k in PENDING_KINDS:
                notes_fb.append(
                    f"area:{_k}：未决 {_n} 面／{_a:.1f} m² "
                    f"已导出工作符号 {PENDING_WORKING_CODE}"
                    "（非标准符号、confirmed_class 空），"
                    "分类仍待实勘/裁定")
            else:
                notes_fb.append(
                    f"area:{_k}：未映射 kind（AREA_CODES 无"
                    f"条目、无符号裁定），{_n} 面／{_a:.1f} "
                    "m² 未导出——不兜底成 401，待 "
                    "kind-mapping 裁定（2026-12-03 阶段二乙）")
        stats["_unresolved_kinds"] = _unres
        try:
            import json as _json
            with open(str(out_path) + ".unresolved.json", "w",
                      encoding="utf-8") as _f:
                _json.dump(_unres, _f, ensure_ascii=False,
                           indent=1)
        except Exception as _e6s:
            print(f"警告：.unresolved.json 写出失败 {_e6s!r}", file=__import__("sys").stderr)
    if not _sidecar:  # fix6 clear stale sidecar
        try:
            import os as _os6
            _up=str(out_path)+".unresolved.json"
            if _os6.path.exists(_up): _os6.remove(_up)
        except Exception as _e6c:
            print(f"警告：旧 .unresolved.json 清理失败 {_e6c!r}", file=__import__("sys").stderr)
    # 浅蓝导出回读审计（2026-12-23）：解析刚写出的 .omap
    # XML 与台账对账（数量/唯一面积/字段/不冒充），并报告
    # 与已确认基底的重叠面积。基底＝areas+canopy 中有
    # AREA_CODES 裁定的已确认面＋oob＋buildings（管线帧
    # 输入几何；forest 为裁冠层前输入面，重叠为上界口径，
    # 明示于 basis）。审计失败不静默：入 stats、导出日志
    # ⚠ 行与 stderr，调用方打印 _fallbacks 即可见。
    _base_geoms = [p for _src in (ctx["canopy"], ctx["areas"])
                   for _k, p in _src
                   if _k not in PENDING_KINDS
                   and AREA_CODES.get(_k) is not None
                   and p is not None]
    _base_geoms += [p for p in (ctx.get("oob") or [])
                    if p is not None]
    _base_geoms += [p for p in (ctx.get("buildings") or [])
                    if p is not None]
    try:
        _pend_audit = audit_pending_omap_export(
            out_path, ledger=_pending,
            base_geoms=_base_geoms,
            unresolved_summary=_summary_in)
    except Exception as _pa_e:
        _pend_audit = {"ok": False,
                       "failures": [f"审计执行失败 {_pa_e!r}"],
                       "warnings": [], "objects": 0,
                       "unique_area_m2": 0.0,
                       "base_overlap_m2": None}
    stats["_pending_export_audit"] = _pend_audit
    stats["_pending_export"] = {
        "symbol": _pend_sym_info,
        "faces": len(_pending), "objects": _pend_objects,
        "unique_area_m2": _pend_audit.get("unique_area_m2"),
        "base_overlap_m2": _pend_audit.get("base_overlap_m2"),
        "base_overlap_basis":
            "pending clipped union ∩ confirmed base input "
            "faces (AREA_CODES kinds + oob + buildings)",
        "audit_ok": _pend_audit.get("ok"),
    }
    if _pending:
        notes_fb.append(
            f"pending 审计：回读 .omap 对象 "
            f"{_pend_audit.get('objects')} 个、唯一面积 "
            f"{_pend_audit.get('unique_area_m2')} m²、与已"
            f"确认基底重叠 "
            f"{_pend_audit.get('base_overlap_m2')} m²、"
            f"{'通过' if _pend_audit.get('ok') else '⚠ 失败'}")
        for _w in _pend_audit.get("warnings") or []:
            notes_fb.append(f"pending 审计警告：{_w}")
        for _f in _pend_audit.get("failures") or []:
            notes_fb.append(f"pending 审计 ⚠ 失败：{_f}")
            print(f"警告：pending 浅蓝导出审计失败：{_f}",
                  file=__import__("sys").stderr)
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
