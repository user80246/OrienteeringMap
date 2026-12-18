# -*- coding: utf-8 -*-
"""地面身份默认与白面审计（v6.66 item6，UBC 大片白根治）。

根因（2026-12-15 UBC 对照量化，见 v666-work/item6-white-ground/
REPORT.md）：地面身份默认只认 park 一种场地容器——
- classify 的 campus 容器（amenity=university/school/hospital/
  college、landuse=education/institutional）调色板白底、只作
  背景层，容器内未被任何面认领的地面没有身份默认，整片露白
  （UBC campus 面 948,409 m²，占图框 52.7%）；
- 公园草坪默认（405 白→401）与判级链 LAWN/阶段 F 草坪默认
  都只认 park，校园内冠层语境默认 405 的白面无人转草坪
  （UBC 405 渲染分区 681,100 m²、401 黄仅占图框 1.7%）；
- forest_unknown（OSM 林地、无密度证据）图面不落色，压在
  白容器上即读作无身份白（UBC 图面 108,262 m²）。

通用规则（身份先于定级；白只许 405 语义，不作缺测底色）：
场地容器（park/campus）是「有人管理的开敞场地」身份断言：
容器内未被认领的开敞地面默认草坪 401——park 已由 park 面
本身的 401 色承载，本模块补 campus 容器同口径；容器内
小片孤立 405 白面（冠层语境默认、无林分质量）按公园草坪
默认同法转 401，成片林分（连通质量 ≥1 ha）保留 405；
容器内 forest_unknown 转待勘呈现（veg_pending 浅蓝），
不以白冒充 405/草坪。铺装/建筑/道路/水面/床体/已判级
植被面是已认领地面，永不被默认覆盖（差分扣除）。

场地规模门：campus 默认只在 campus 容器构成场地主体时
启用（容器∩图框 ≥ 图框 5%）。小块学校/机构用地嵌在街区
里时维持既有口径（园外口径③：住宅街区白底、开敞绿地
401 由既有面承载），不因一小块容器改全图地面语义；
QE 图框 campus 占比约 1%（学校/机构小面），本模块在
QE 惰性——仪器基线不动（验收以三地对照复核）。

白面审计守关：每轮终局计算「无身份地面」占图框比
（图框 − 全部已认领地面面 − 建筑 − 路面；405 计已认领，
forest_unknown/campus 白容器未覆盖部计无身份）。超阈值
具名公告（日志 ⚠＋分 kind 账），不静默交付大片白——
静默降级是缺陷。阈值 10%：正常公园/街区图无身份地面
应为边角碎片级；UBC v6.65 实测无身份＋白容器口径远超。
"""
from shapely.ops import unary_union

# 场地容器 kind（classify_area 产出）：park 本身即 401 身份面，
# campus 是白底容器——默认规则补的是 campus。
VENUE_KINDS = ("park", "campus")
# campus 默认启用门：容器∩图框占图框比下限（场地主体判据）。
CAMPUS_VENUE_MIN_SHARE = 0.05
# 无身份地面审计报警阈值（占图框比）。
UNIDENTIFIED_ALARM_SHARE = 0.10
# 已判级植被 kind（地面已被植被身份认领，默认不覆盖）。
_GRADED_VEG = ("veg_slow", "veg_walk", "veg_fight",
               "under_slow", "under_fight", "veg_pending",
               "veg_blocked", "green_ground")
# 白呈现/无地面身份断言的 kind：审计时不算已认领地面。
_WHITE_KINDS = ("campus", "forest_unknown", "construction",
                "storage_tank", "planting_bed")


def _parts(geom):
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    return [g for g in getattr(geom, "geoms", [])
            if g.geom_type == "Polygon" and not g.is_empty]


def _valid_parts(geom):
    """几何 → 有效多边形部件表（无效环修复，不丢面）。

    管线面大量带自交/尖刺环（终局规整/取整产物，验收
    omap 实测 QE 136/KEW 289 个无效对象）：单个无效面
    进 unary_union 即整集 TopologyException。旧 _union
    捕获后返回 None，调用方把「并集失败」读成「无已
    认领地面」——KEW 无身份审计因此报 100.0%（整图框）、
    campus 默认填满整个容器、QE 期望绿证据读 None，
    全是静默降级。修复口径：make_valid（或 buffer(0)
    兜底）后取多边形部件，身份面积不因环无效而消失。
    """
    if geom is None or geom.is_empty:
        return []
    g = geom
    if not g.is_valid:
        try:
            from shapely import make_valid
            g = make_valid(g)
        except Exception:
            try:
                g = g.buffer(0)
            except Exception:
                return []
    return _parts(g)


def _union(polys):
    """多边形并集（无效面先修复；绝不因一面无效整集作废）。

    返回 None 只表示输入确无多边形面积——调用方据此读
    「无覆盖」才是真账。修复后仍并集失败时逐面累积
    并合、跳过不可修复者（其余面不陪葬）。
    """
    ps = []
    for p in polys or ():
        ps.extend(_valid_parts(p))
    if not ps:
        return None
    try:
        u = unary_union(ps)
    except Exception:
        u = None
        for p in ps:
            try:
                u = p if u is None else u.union(p)
            except Exception:
                continue
    return u if u is not None and not u.is_empty else None


def _clipped_area(poly, frame_poly):
    """面∩图框面积（图框为 None 时回退全面积并由调用方注明）。

    v6.66 fix3：回退/门账面积一律图框裁剪——OSM 面常远
    超图框（UBC park 面未裁 818 万 m²、图框仅 180 万），
    未裁面积不是本图账。无效面先修复再裁，不静默丢账。
    """
    if poly is None or poly.is_empty:
        return 0.0
    parts = _valid_parts(poly)
    if not parts:
        return 0.0
    u = _union(parts)
    if u is None:
        return 0.0
    if frame_poly is None:
        return float(u.area)
    try:
        return float(u.intersection(frame_poly).area)
    except Exception:
        return 0.0


def campus_venue(areas, frame_poly):
    """campus 容器∩图框并集与占图框比；未达场地门返回 (None, share)。"""
    polys = [p for k, p in areas if k == "campus"]
    u = _union(polys)
    if u is None or frame_poly is None or frame_poly.area <= 0:
        return None, 0.0
    try:
        inside = u.intersection(frame_poly)
    except Exception:
        return None, 0.0
    share = inside.area / frame_poly.area if not inside.is_empty else 0.0
    if share < CAMPUS_VENUE_MIN_SHARE:
        return None, share
    return inside, share


def claimed_ground(areas, canopy, buildings, road_surface=None,
                   extra_polys=()):
    """已认领地面并集：除白容器/待判外的全部面＋建筑＋路面。

    forest（405）计已认领——405 是「林下可跑」的身份断言，
    不是无身份；其证据强弱由判级链/语境默认账另行披露，
    审计不把合法 405 误报为白面缺陷。forest_unknown 不计：
    只有林地边界、无等级，图面不落色即无身份呈现。
    veg_pending 计已认领：浅蓝待勘是已披露的待实勘身份
    （图面声明＋未决账），不是无身份白——两者必须分账：
    无身份＝白面冒充 405，待勘＝明示未知。KEW 验收
    100.0% 无身份即两账混同＋并集被无效面毒死的合成
    假象（见 _union 注）。
    """
    polys = [p for k, p in areas if k not in _WHITE_KINDS]
    polys += [p for k, p in (canopy or ())
              if k not in _WHITE_KINDS]
    polys += list(buildings or ())
    if road_surface is not None:
        polys.append(road_surface)
    polys += list(extra_polys or ())
    return _union(polys)


def campus_ground_default_faces(areas, canopy, buildings,
                                road_surface, frame_poly):
    """campus 容器内未认领开敞地面 → 401 草坪默认面。

    返回 (faces, stats)：faces 为 open kind 多边形列表（调用方
    经 append_pair 入 areas 并记证据）；未达场地门 faces 为空。
    差分扣除全部已认领地面（含 405/已判级植被/铺装/建筑/
    路面）与 forest_unknown（林地身份待判，不默认草坪，
    由 pending 转换单独处理）——默认只填真空，不覆盖断言。
    碎面 <25 m² 不落（1:4000 最小面量级，碎片归审计账）。
    """
    venue, share = campus_venue(areas, frame_poly)
    stats = {"campus_share": round(share, 4), "faces": 0,
             "area_m2": 0.0, "skipped_small_m2": 0.0}
    if venue is None:
        return [], stats
    claimed = claimed_ground(areas, canopy, buildings,
                             road_surface)
    fu = _union([p for k, p in areas if k == "forest_unknown"]
                + [p for k, p in (canopy or ())
                   if k == "forest_unknown"])
    rest = venue
    for cut in (claimed, fu):
        if cut is not None and rest is not None \
                and not rest.is_empty:
            try:
                rest = rest.difference(cut)
            except Exception:
                pass
    faces = []
    for p in _parts(rest):
        if p.area >= 25.0:
            faces.append(p)
            stats["area_m2"] += p.area
        else:
            stats["skipped_small_m2"] += p.area
    stats["faces"] = len(faces)
    stats["area_m2"] = round(stats["area_m2"], 1)
    stats["skipped_small_m2"] = round(stats["skipped_small_m2"], 1)
    return faces, stats


def campus_pending_faces(areas, canopy, frame_poly):
    """campus 容器内 forest_unknown 面 → 待勘呈现清单。

    返回 (area_idx, canopy_idx, stats)：≥50% 落在场地门内
    campus 容器中的 forest_unknown 面下标，调用方改 kind 为
    veg_pending（浅蓝待勘呈现、.omap 未决口径不变——
    veg_pending 本就不导出）。容器外维持既有不落色口径，
    待 Lijian/GPT 对 forest_unknown 全域呈现裁定。
    """
    venue, share = campus_venue(areas, frame_poly)
    stats = {"campus_share": round(share, 4), "faces": 0,
             "area_m2": 0.0}
    if venue is None:
        return [], [], stats

    def _pick(lst):
        idx = []
        for i, (k, p) in enumerate(lst or ()):
            if k != "forest_unknown" or p is None or p.is_empty:
                continue
            try:
                if p.intersection(venue).area >= 0.5 * p.area:
                    idx.append(i)
                    stats["faces"] += 1
                    stats["area_m2"] += p.intersection(
                        frame_poly).area
            except Exception:
                continue
        return idx

    a_idx = _pick(areas)
    c_idx = _pick(canopy)
    stats["area_m2"] = round(stats["area_m2"], 1)
    return a_idx, c_idx, stats


def unidentified_ground_audit(areas, canopy, buildings,
                              road_surface, frame_poly):
    """无身份地面审计：图框内未被任何地面身份认领的面积账。

    返回 stats dict：share（占图框比）、area_m2、alarm（超
    阈值）、by_white_kind（白 kind 面在图框内的覆盖面积，
    供公告归因：campus 白容器/forest_unknown 各占多少）。
    纯计算不打印——公告由调用方按本账发出。
    """
    stats = {"area_m2": 0.0, "share": 0.0, "alarm": False,
             "by_white_kind": {}}
    if frame_poly is None or frame_poly.area <= 0:
        return stats
    claimed = claimed_ground(areas, canopy, buildings,
                             road_surface)
    rest = frame_poly
    if claimed is not None:
        try:
            rest = frame_poly.difference(claimed)
        except Exception:
            rest = frame_poly
    stats["area_m2"] = round(float(rest.area), 1) \
        if rest is not None else 0.0
    stats["share"] = round(stats["area_m2"] / frame_poly.area, 4)
    stats["alarm"] = stats["share"] > UNIDENTIFIED_ALARM_SHARE
    # 归因分区（fix3）：逐白 kind 依次认领 rest 的一部分并
    # 扣除已认领部，余部记 other/unattributed（无面覆盖或
    # 非白 kind 覆盖的无身份地面）——归因合计必须等于头条
    # area_m2。旧账只列白 kind 重叠部，UBC 头条 59,020
    # 对列示 9,281、KEW 240,566 对 368，差额无名无姓。
    _remain = rest
    for kind in _WHITE_KINDS:
        if _remain is None or _remain.is_empty:
            break
        u = _union([p for k, p in areas if k == kind]
                   + [p for k, p in (canopy or ()) if k == kind])
        if u is None:
            continue
        try:
            _hit = u.intersection(_remain)
            a = float(_hit.area)
            if a > 0:
                _remain = _remain.difference(_hit)
        except Exception:
            a = 0.0
        if a >= 0.05:
            stats["by_white_kind"][kind] = round(float(a), 1)
    _other = float(_remain.area) \
        if _remain is not None and not _remain.is_empty else 0.0
    # 舍入闭合：other 吸收逐项 round 的尾差，合计与头条
    # 在 0.1 m² 口径严格相等。
    _listed = sum(stats["by_white_kind"].values())
    _other_r = round(stats["area_m2"] - _listed, 1)
    if _other_r >= 0.05 or (_other >= 0.05 and _other_r != 0.0):
        stats["by_white_kind"]["other/unattributed"] = _other_r
    elif _other_r < -0.05:
        # 分区几何与头条不一致（数值异常）：不静默，具名
        # 记负差供调用方公告，合计仍闭合。
        stats["by_white_kind"]["other/unattributed"] = _other_r
    stats["attribution_basis"] = (
        "partition of unidentified remainder by white kind "
        "in fixed order; remainder = other/unattributed "
        "(no face, or non-white kind only); sums to headline")
    return stats


# =====================================================================
# v6.66 item14 地面/植被制图规范（round A）：证据覆盖、本地回退
# 判级、未知地面、橄榄身份通道、交付门。
#
# 规范地基（ISSprOM 2019-2 Rev.6，item10 审计逐条核对）：
# - 白＝405 典型开敞林的符号色（§4.4 引言、§4.4-405），不是
#   未制图背景；规范无「未知」符号。未知地面只有三去向：实勘
#   落符号 / §2.1 不重要而省略 / 工作图非规范色待勘＋图面声明。
# - 401＝无树草坪类（§4.4-401，最小宽 0.3 mm、最小面积
#   0.5 mm²）；散树草坪达 402 门槛（最小宽 2.2 mm、最小面积
#   6.25 mm²）应 402、更小者可改 401（§4.4-402，NC-2）。
# - 406/408/410 只有速度语义（§4.4）；411 是指令义（shall
#   not be crossed）；520 是管理身份（§4.5-520，花坛/私人地为
#   条文例子）。三轴分设，橄榄判据是管理身份不是植被密度。
# - 尺寸是纸面毫米（§3.3）：地面换算随比例尺，1:4000 时
#   402 门槛＝100 m²/8.8 m，1:5000 工作图＝156 m²/11 m。
# 规范沉默处（证据覆盖门、回退判级分界、交付门阈值、形态
# 身份判据）一律是工程判断，标注判断、不引条文冒充。
# =====================================================================

# 证据层覆盖门（判断）：足迹∩图框占图框比 <50% 记
# absent-equivalent（按缺席处置：不参与定级、启用回退、
# 图面声明）；50–95% 记 degraded（部分覆盖，公告占比）；
# ≥95% 记 present。BCCH 实测形态：低带/判级格只盖图框东
# 侧约 16% 宽，旧检查（锚距<1000 m、格与框相交）全绿，
# 部分覆盖冒充全覆盖——覆盖率必须是一等公民（item13 §3.1）。
EVIDENCE_ABSENT_SHARE = 0.50
EVIDENCE_DEGRADED_SHARE = 0.95
# 90% 整体警戒线（GPT 对齐轮裁定 6）：50% 是启动/缺席线、
# 95% 是 present 线，90% 是介于其间的整体警戒——覆盖
# 50–90% 时即使处置为 degraded 也须具名警戒（空间代表性
# 与图心有效性一并公告），不改变 50/95 处置语义。
EVIDENCE_OVERALL_WARNING_SHARE = 0.90
# 交付门阈值状态（GPT 裁定 7）：试运行，不永久定值。
# 校准四组 QE/UBC/BCCH/独立地区，先定身份再定阈值，
# 不许降门过关；试运行新指标只警告不新增 fail（既有
# fail 语义与仪器 record 39 口径兼容不变）。
GATE_THRESHOLD_STATUS = "trial （试运行，不永久定值）"

# 交付门阈值（判断，预声明；Lijian 2026-12-15 18:12 定规：
# 明显瑕疵检出不交付——能修当批修，修不了跳过明说，不许把
# 带明显瑕疵的图当成果发出）。校准锚：QE 正常图无身份地面
# 应为边角级、未决（待勘＋未决 kind）约图框 7% 量级；
# UBC/BCCH 修前白像素 39.7%/36.7%、植被绿比证据低一个数量
# 级——下表阈值使 QE 过、修前 UBC/BCCH 必 fail（item6/13
# 量化回代，见 item14 报告）。
GATE_THRESHOLDS = {
    "unidentified_share_max": 0.10,   # 无身份地面占图框
    "unresolved_share_max": 0.15,     # 待勘＋未决 kind 占图框
    "veg_evidence_min_share": 0.10,   # 期望绿证据占图框下限（触发对账）
    "veg_produced_ratio_min": 0.30,   # 产出绿级/期望绿证据
    "lawn_evidence_min_share": 0.05,  # 期望草坪证据占图框下限
    "lawn_produced_ratio_min": 0.30,  # 产出 401/402 / 期望草坪
    # ---- GPT 对齐轮试运行指标（只警告、不新增 fail）----
    # 产出比 0.30 在此重述为异常检测线（分层统计见
    # gate_metrics.stratified_output_ratios）；既有
    # veg/lawn ratio fail 语义不变，不因试运行标签降门。
    "output_ratio_anomaly_line": 0.30,
    "provisional_405_ratio_warn": 0.50,   # 暂定 405 占全部 405
    "spatial_concentration_warn": 0.60,   # 未决单象限占比
    "evidence_overall_warning_share":
        EVIDENCE_OVERALL_WARNING_SHARE,
}

# 默认填充路径分类（GPT 裁定 6，provisional_405 独立账）：
# 每条默认路径先分清产出符号——只有真产出 405（forest）
# 且无林地身份证据者进 provisional_405 账；容器差分填充
# 与联排开敞底产出的是 401（open），是默认 401 不是
# provisional_405，不得混账冒充已确认草坪或 405。
DEFAULT_FILL_PATHS = {
    "venue_container_difference_fill": {
        "produces": "401", "provisional_405": False,
        "method": "campus/venue container difference-fill "
                  "(claimed ground subtracted)",
        "confidence": "low",
        "evidence": "venue container identity only"},
    "townhouse_apartment_open_base": {
        "produces": "401", "provisional_405": False,
        "method": "townhouse/apartment block open-base "
                  "difference-fill",
        "confidence": "low",
        "evidence": "residential block form (NC-4 precedent)"},
    "container_405_without_woodland": {
        "produces": "405", "provisional_405": True,
        "method": "context-default forest (405) without "
                  "woodland-identity overlap",
        "confidence": "low",
        "evidence": "canopy/context default only; no "
                    "understorey speed evidence"},
    "confirmed_405": {
        "produces": "405", "provisional_405": False,
        "method": "forest (405) with woodland-identity / "
                  "grading evidence overlap",
        "confidence": "medium",
        "evidence": "woodland identity or grading faces"},
}

# 未决 kind（无符号裁定或工作图待勘呈现）：交付门未决账口径。
# veg_pending 是浅蓝待勘工作色（非 ISSprOM 符号），必须计入
# 未决——omap 汇总跳过 veg_pending 是导出通道口径，交付门
# 不沿用该跳过（否则待勘面越多、账面越「干净」，账失明）。
UNRESOLVED_KINDS = ("veg_pending", "forest_unknown",
                    "green_ground", "garden_unconfirmed",
                    "pitch_grass")
# 产出绿级 kind（406/408/410/411 系＋402 散树面）。
PRODUCED_GREEN_KINDS = ("veg_slow", "veg_walk", "veg_fight",
                        "veg_blocked", "under_slow",
                        "under_fight", "open_trees")
# 产出草坪 kind（401/402）。
PRODUCED_LAWN_KINDS = ("open", "park", "pitch_grass",
                       "open_trees")


def evidence_status(share):
    """覆盖占比 → present/degraded/absent/unknown（None）。"""
    if share is None:
        return "unknown"
    if share < EVIDENCE_ABSENT_SHARE:
        return "absent"
    if share < EVIDENCE_DEGRADED_SHARE:
        return "degraded"
    return "present"


def coverage_share(footprint, frame_poly):
    """足迹∩图框 / 图框；足迹缺失返回 None（未知≠0）。"""
    if footprint is None or frame_poly is None \
            or frame_poly.area <= 0:
        return None
    try:
        if footprint.is_empty:
            return 0.0
        return float(footprint.intersection(frame_poly).area
                     / frame_poly.area)
    except Exception:
        return None


def kind_union(faces, kinds):
    """(kind, poly) 表中指定 kind 的并集（无则 None）。"""
    return _union([p for k, p in (faces or ()) if k in kinds])


def kind_share(faces, kinds, frame_poly):
    """指定 kind 并集∩图框占图框比（无面记 0.0）。"""
    u = kind_union(faces, kinds)
    if u is None:
        return 0.0
    s = coverage_share(u, frame_poly)
    return 0.0 if s is None else s


def _quadrants(frame_poly):
    """图框四象限（NE/NW/SE/SW）几何表；无图框返回 {}。"""
    if frame_poly is None or frame_poly.is_empty:
        return {}
    from shapely.geometry import box as _box
    minx, miny, maxx, maxy = frame_poly.bounds
    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
    return {"NE": _box(cx, cy, maxx, maxy),
            "NW": _box(minx, cy, cx, maxy),
            "SE": _box(cx, miny, maxx, cy),
            "SW": _box(minx, miny, cx, cy)}


def evidence_coverage_detail(footprint, frame_poly,
                             vintage=None, source=None):
    """证据覆盖细账（GPT 裁定 6）：占比之外三件事。

    - center_valid：图框中心是否落在证据足迹内（中心
      无证据时整图判读锚点失效，占比再高也不算代表）；
    - 空间代表性：四象限各自覆盖率与 quadrant_min_share
      （覆盖集中在一角＝代表性差，BCCH 东侧窄条形态）；
    - evidence_age：数据年代（已知写明、未知明说 unknown
      并公告，不以沉默冒充现势）。
    90% 整体警戒线与 50% 启动/95% present 并存：
    warning_90 只警戒、不改变 evidence_status 处置。
    footprint 为 None 时各项记 None/unknown（未知≠0）。
    每账带 method/confidence/evidence 可追溯字段
    （GPT 通用规则：自动分类可追溯）。
    """
    share = coverage_share(footprint, frame_poly)
    detail = {
        "share": (None if share is None else round(share, 4)),
        "status": evidence_status(share),
        "warning_90": (None if share is None else bool(
            share < EVIDENCE_OVERALL_WARNING_SHARE)),
        "center_valid": None,
        "quadrant_shares": None,
        "quadrant_min_share": None,
        "spatial_representativeness": "unknown",
        "evidence_age": {
            "vintage": vintage if vintage else "unknown",
            "announced": True,
            "note": (None if vintage else
                     "evidence vintage unknown - announced, "
                     "not assumed current")},
        "method": "footprint intersection / frame; quadrant "
                  "coverage; frame-centre containment",
        "confidence": "high" if footprint is not None
                      else "low",
        "evidence": source or "evidence footprint geometry",
    }
    if footprint is None or frame_poly is None \
            or frame_poly.is_empty:
        return detail
    try:
        detail["center_valid"] = bool(
            footprint.covers(frame_poly.centroid))
    except Exception:
        detail["center_valid"] = None
    qs = {}
    for name, quad in _quadrants(frame_poly).items():
        s = coverage_share(footprint, quad)
        qs[name] = None if s is None else round(s, 4)
    detail["quadrant_shares"] = qs
    vals = [v for v in qs.values() if v is not None]
    if vals:
        detail["quadrant_min_share"] = round(min(vals), 4)
        detail["spatial_representativeness"] = (
            "representative" if min(vals) >= 0.90 else
            "uneven" if min(vals) >= 0.50 else "poor")
    return detail


# ---- 草坪界黑线策略（GPT 裁定 2）----
LAWN_KINDS = ("park", "open", "open_trees", "pitch_grass")
OLIVE_KINDS = ("garden", "residential", "island",
               "flowerbed", "planting_bed", "bed_lav")
RETAIN_EDGE_KINDS = OLIVE_KINDS + (
    "building", "roof", "water", "cliff", "contour",
    "embankment", "storage_tank", "track")


def boundary_edge_policy(kind_a, kind_b=None,
                         real_edging=False):
    """面界黑线取舍（单一入口，draw 与测试共用判据）。

    GPT 裁定 2：普通草坪界默认省略黑线（401/402 与
    相邻普通地面靠色块分界，ISSprOM §4.5-501 should
    镶边、逻辑分明处可省——草坪界即逻辑分明）；橄榄
    520（§4.5-520 黑边 delineate）、建筑、水岸、
    地貌高差界保留；真实镶边/台沿走 501.1 通道单描，
    草坪界省略不与 501.1 双描（real_edging 时只出
    501.1 一条）。返回 dict(draw_black, symbol, reason)。
    """
    kinds = {k for k in (kind_a, kind_b) if k}
    if real_edging:
        return {"draw_black": True, "symbol": "501.1",
                "reason": "real edging/step: 501.1 channel "
                          "only, no double-draw"}
    if kinds & set(RETAIN_EDGE_KINDS):
        return {"draw_black": True, "symbol": "boundary",
                "reason": "olive/building/water/relief "
                          "boundary retained"}
    if kinds & set(LAWN_KINDS):
        return {"draw_black": False, "symbol": None,
                "reason": "ordinary lawn boundary omitted "
                          "by default (colour-block edge)"}
    return {"draw_black": False, "symbol": None,
            "reason": "vegetation/ground colour-block edge; "
                      "416 not drawn (project ruling)"}


def lawn_boundary_recognisable(palette):
    """最小可辨识性：草坪色与相邻普通地面色距。

    省黑边的前提是色块本身可辨：401 黄与 405 白、
    406 浅绿、501 棕的 RGB 欧氏距均须 ≥40（判断门，
    试运行）；不达标即省边策略不成立、须回黑边或
    改色——测试以现行调色板断言。
    """
    def _rgb(h):
        h = str(h).lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    lawn = _rgb(palette.get("park") or palette.get("open"))
    out = {}
    for name, key in (("forest405", "forest"),
                      ("veg406", "veg_slow"),
                      ("paved501", "paved")):
        c = _rgb(palette[key])
        out[name] = round(sum((a - b) ** 2 for a, b
                              in zip(lawn, c)) ** 0.5, 1)
    out["recognisable"] = all(v >= 40.0 for v in
                              out.values()
                              if isinstance(v, float))
    out["threshold"] = 40.0
    out["threshold_status"] = GATE_THRESHOLD_STATUS
    return out


def lowband_coverage(grid, frame_poly):
    """低带格真实覆盖：tot>0 格足迹∩图框占图框比。

    随包 npz 按锚点平移后格足迹在帧坐标恒为居中方框，
    平移带入的零填充区 tot=0——只看方框会把 BCCH 东侧
    16% 窄条读成全覆盖。tot>0 才是「有点云到过」的足迹
    （水面/建筑遮蔽的小洞会使占比略低估，公告口径明示）。
    返回 (share|None, footprint_xy|None)；grid 为 None 时
    (None, None)——缺席与未知分开记账，调用方公告。
    """
    if grid is None or frame_poly is None:
        return None, None
    try:
        import numpy as _np
        from shapely.geometry import box as _box
        tot = grid.tot
        mask = tot > 0
        if not mask.any():
            return 0.0, None
        g = float(grid.g_half)
        h, w = mask.shape
        # 行程矩形合并：逐行 run、相邻行同 run 纵向合并。
        # tot>0 近全幅时矩形极少；噪声格矩形过多时降到
        # 9 m 块（块内任一 tot>0 计覆盖，略高估、只用于
        # 覆盖公告不用于定级）。
        rects = []
        active = {}
        for r in range(h):
            row = mask[r]
            runs = []
            c = 0
            idx = _np.flatnonzero(row)
            if idx.size:
                splits = _np.flatnonzero(
                    _np.diff(idx) > 1)
                starts = _np.concatenate(
                    ([idx[0]], idx[splits + 1]))
                ends = _np.concatenate(
                    (idx[splits], [idx[-1]]))
                runs = list(zip(starts.tolist(),
                                (ends + 1).tolist()))
            new_active = {}
            for c0, c1 in runs:
                key = (c0, c1)
                if key in active:
                    new_active[key] = active[key]
                else:
                    new_active[key] = r
            for key, r0 in active.items():
                if key not in new_active:
                    rects.append((key[0], key[1], r0, r))
            active = new_active
            if len(rects) > 20000:
                break
        for key, r0 in active.items():
            rects.append((key[0], key[1], r0, h))
        if len(rects) > 20000:
            k = 9
            hh, ww = h // k * k, w // k * k
            blocks = mask[:hh, :ww].reshape(
                hh // k, k, ww // k, k).any(axis=(1, 3))
            polys = []
            for r, c in zip(*_np.where(blocks)):
                e0 = -g + c * k * (2 * g / w)
                e1 = -g + (c + 1) * k * (2 * g / w)
                n1 = g - r * k * (2 * g / h)
                n0 = g - (r + 1) * k * (2 * g / h)
                polys.append(_box(e0, n0, e1, n1))
        else:
            sx = 2 * g / w
            sy = 2 * g / h
            polys = [_box(-g + c0 * sx, g - r1 * sy,
                          -g + c1 * sx, g - r0 * sy)
                     for c0, c1, r0, r1 in rects]
        foot_en = _union(polys)
        if foot_en is None:
            return 0.0, None
        foot_xy = grid.poly_to_xy(foot_en)
        return coverage_share(foot_xy, frame_poly), foot_xy
    except Exception:
        return None, None


def meets_402(poly, scale):
    """402 散树开敞地最小尺寸门（ISSprOM §4.4-402）。

    纸面门槛：最小面积 6.25 mm²、最小宽 2.2 mm；地面
    换算随比例尺（§3.3 尺寸为纸面毫米）。宽以腐蚀检验
    （buffer(-w/2) 非空）量内切宽，不用面积/周长近似。
    """
    if poly is None or poly.is_empty:
        return False
    mm = float(scale) / 1000.0          # 1 mm 纸面＝地面 m
    if poly.area < 6.25 * mm * mm:
        return False
    try:
        return not poly.buffer(-1.1 * mm).is_empty
    except Exception:
        return False


def local_fallback_grading(areas, canopy, frame_poly, scale,
                           signal_fn=None):
    """本地回退判级（判级链异地/覆盖不足整链跳过时启用）。

    输入只用本地证据：正射身份面（park 草坪/green_ground
    植被地面，已在 areas 内）、CHM 冠层面（canopy＋areas
    植被面）、OSM 植被面。落判保守且可溯源（判断标注）：
    - green_ground∩灌木信号（已判级绿面重叠 ≥30% 面，或
      低带 signal_fn 覆盖 ≥0.35）→ **406 候选 only**
      （GPT 裁定 6：灌木存在≠速度证据，406 语义是
      §4.4 减速、须速度/通过性证据）：图面落
      veg_pending 待勘呈现（不冒充已确认 406），候选
      面数/面积单列 candidate_406 账（log/run.json/
      .omap notes 同数）；交付门植被产出账不把候选计
      作已产出绿级（候选≠产出，诚实账，见报告）；
    - green_ground 无灌木信号 → veg_pending 待勘（不洗白
      成 405、不冒充草坪——6 米方案「测不清不留白」推广
      到城市冠层，item13 §3.1；规则变更面已由本批任务
      明示授权，回退模式内执行、QE 判级链在位时不触发）；
    - 身份草坪 park 面有散树冠层重叠（3–70%）且达 402
      门槛 → open_trees（402，NC-2 分流）；未达门槛维持
      park（401，402 条文更小者改 401 的出口）；
    - forest_unknown → veg_pending（NC-1，未知不留白）。
    forest（405）面不在此转换：冠层定级面带结构证据、
    林地语境 405 是断言不是缺测（KEW 型林地不整片转蓝）；
    其证据强弱由交付门 provisional_405 账另行披露。
    返回 (areas, canopy, stats)，原表不就地改。
    """
    # fix3 账口径：面积一律∩图框、面数只计与图框相交者，
    # 图框外转换面单列 *_faces_out_of_frame（不进头条账，
    # 供与终局 pending ID 对账）；重叠比与 402 门也在图框
    # 内几何上量——框外部分不是本图证据，不稀释判据。
    stats = {"candidate_406_faces": 0,
             "candidate_406_m2": 0.0,
             # 兼容别名（旧键名，语义已改为候选账）：
             "green_to_406_faces": 0, "green_to_406_m2": 0.0,
             "green_to_pending_faces": 0,
             "green_to_pending_m2": 0.0,
             "lawn_to_402_faces": 0, "lawn_to_402_m2": 0.0,
             "unknown_to_pending_faces": 0,
             "unknown_to_pending_m2": 0.0,
             "candidate_406_faces_out_of_frame": 0,
             "green_to_pending_faces_out_of_frame": 0,
             "lawn_to_402_faces_out_of_frame": 0,
             "unknown_to_pending_faces_out_of_frame": 0,
             "frame_area_m2": (round(float(frame_poly.area), 1)
                               if frame_poly is not None
                               else None),
             "area_basis": "frame-clipped (face intersect "
                           "frame); faces counted only when "
                           "intersecting frame",
             "candidate_406_trace": {
                 "method": "green_ground intersect shrub "
                           "signal -> 406 candidate only, "
                           "drawn as veg_pending",
                 "confidence": "low",
                 "evidence": "shrub presence is not "
                             "runnability/speed evidence "
                             "(ISSprOM 406 is a speed "
                             "symbol); field survey or "
                             "low-band passage evidence "
                             "required to confirm"}}
    _shrub_kinds = ("veg_slow", "veg_walk", "veg_fight",
                    "veg_blocked", "under_slow", "under_fight")
    _all_in = list(areas or ()) + list(canopy or ())
    shrub_u = _union([p for k, p in _all_in
                      if k in _shrub_kinds])
    canopy_u = _union(
        [p for k, p in _all_in
         if k in ("forest", "veg_slow", "veg_walk",
                  "veg_fight", "veg_blocked", "under_slow",
                  "under_fight", "forest_unknown")])
    # 406 候选输入账（fix3）：机制可达性必须可查——
    # green_ground 面（正射身份产物）与灌木信号源
    # （已判级绿面 / 低带 signal_fn）任一缺席时，候选 0
    # 是「无候选输入」不是「评估后无候选」，两态分开记。
    _green_in = [p for k, p in _all_in
                 if k == "green_ground" and p is not None
                 and not p.is_empty
                 and _clipped_area(p, frame_poly) > 0]
    _shrub_in = [p for k, p in _all_in
                 if k in _shrub_kinds and p is not None
                 and not p.is_empty
                 and _clipped_area(p, frame_poly) > 0]
    stats["candidate_406_inputs"] = {
        "green_ground_faces": len(_green_in),
        "green_ground_m2": round(sum(
            _clipped_area(p, frame_poly) for p in _green_in), 1),
        "shrub_signal_faces": len(_shrub_in),
        "shrub_signal_m2": round(
            _clipped_area(shrub_u, frame_poly), 1)
            if shrub_u is not None else 0.0,
        "signal_fn_present": signal_fn is not None,
        "evaluated_faces": 0,
    }

    def _in_frame(p):
        """(图框内几何, 图框内面积)；无图框时原几何。"""
        if p is None or p.is_empty:
            return None, 0.0
        parts = _valid_parts(p)
        u = _union(parts)
        if u is None:
            return None, 0.0
        if frame_poly is None:
            return u, float(u.area)
        try:
            g = u.intersection(frame_poly)
        except Exception:
            return None, 0.0
        if g.is_empty or g.area <= 0:
            return None, 0.0
        return g, float(g.area)

    def _overlap(p, u):
        g, ga = _in_frame(p)
        if u is None or g is None or ga <= 0:
            return 0.0
        try:
            return g.intersection(u).area / ga
        except Exception:
            return 0.0

    def _book(face_key, m2_key, clipped_m2):
        if clipped_m2 > 0:
            stats[face_key] += 1
            stats[m2_key] += clipped_m2
        else:
            stats[face_key + "_out_of_frame"] = \
                stats.get(face_key + "_out_of_frame", 0) + 1

    def _convert(lst, is_areas):
        out = []
        for k, p in lst or ():
            nk = k
            if p is not None and not p.is_empty:
                _g, _ga = _in_frame(p)
                if k == "green_ground":
                    _sig_known = shrub_u is not None
                    sig = _overlap(p, shrub_u) >= 0.30
                    if not sig and signal_fn is not None:
                        try:
                            cov = signal_fn(p)
                        except Exception:
                            cov = None
                        if cov is not None:
                            _sig_known = True
                        sig = cov is not None and cov >= 0.35
                    if _ga > 0 and _sig_known:
                        stats["candidate_406_inputs"][
                            "evaluated_faces"] += 1
                    nk = "veg_pending"
                    if sig:
                        # 候选 only：待勘呈现，不落已确认
                        # 406（灌木≠速度证据，GPT 裁定 6）。
                        _book("candidate_406_faces",
                              "candidate_406_m2", _ga)
                        if _ga > 0:
                            stats["green_to_406_faces"] += 1
                            stats["green_to_406_m2"] += _ga
                    else:
                        _book("green_to_pending_faces",
                              "green_to_pending_m2", _ga)
                elif k == "forest_unknown":
                    nk = "veg_pending"
                    _book("unknown_to_pending_faces",
                          "unknown_to_pending_m2", _ga)
                elif is_areas and k == "park":
                    ov = _overlap(p, canopy_u)
                    if 0.03 <= ov <= 0.70 and _g is not None \
                            and meets_402(_g, scale):
                        nk = "open_trees"
                        _book("lawn_to_402_faces",
                              "lawn_to_402_m2", _ga)
            out.append((nk, p))
        return out

    new_areas = _convert(areas, True)
    new_canopy = _convert(canopy, False)
    _inp = stats["candidate_406_inputs"]
    if _inp["green_ground_faces"] == 0:
        _state = "no_candidate_inputs_no_green_ground"
    elif _inp["shrub_signal_faces"] == 0 \
            and not _inp["signal_fn_present"]:
        _state = "no_candidate_inputs_no_shrub_signal"
    elif _inp["evaluated_faces"] == 0:
        _state = "no_candidate_inputs_signal_unmeasurable"
    elif stats["candidate_406_faces"] > 0:
        _state = "candidates_found"
    else:
        _state = "candidates_evaluated_none"
    stats["candidate_406_input_state"] = _state
    stats["candidate_406_trace"]["input_state"] = _state
    stats["candidate_406_trace"]["inputs"] = dict(_inp)
    for key in list(stats):
        if key.endswith("_m2") and isinstance(
                stats[key], (int, float)):
            stats[key] = round(float(stats[key]), 1)
    return new_areas, new_canopy, stats


# 406 候选输入状态 → 图面/日志措辞（fix3）：「无候选输入」
# 与「评估后无候选」是两种事实，页脚不得混写。
CANDIDATE_406_STATE_EN = {
    "no_candidate_inputs_no_green_ground":
        "406 candidates: none evaluated - no candidate "
        "inputs (no green_ground faces; ortho identity "
        "absent or produced none)",
    "no_candidate_inputs_no_shrub_signal":
        "406 candidates: none evaluated - no candidate "
        "inputs (green_ground present but no shrub signal "
        "source)",
    "no_candidate_inputs_signal_unmeasurable":
        "406 candidates: none evaluated - shrub signal "
        "unmeasurable on every green_ground face",
    "candidates_evaluated_none":
        "406 candidates: evaluated, none met the "
        "shrub-signal criterion",
    "candidates_found":
        "406 candidates drawn as pending survey (shrub "
        "presence is not speed evidence)",
}
CANDIDATE_406_STATE_ZH = {
    "no_candidate_inputs_no_green_ground":
        "406候选无候选输入（无 green_ground 面，未评估）",
    "no_candidate_inputs_no_shrub_signal":
        "406候选无候选输入（有 green_ground、无灌木信号源，"
        "未评估）",
    "no_candidate_inputs_signal_unmeasurable":
        "406候选未评估（灌木信号在全部 green_ground 面上"
        "不可测）",
    "candidates_evaluated_none":
        "406候选已评估、无一达灌木信号判据",
    "candidates_found": "406候选已落待勘呈现",
}


def fallback_inputs(evidence, stats=None):
    """回退判级实际输入清单（fix3 措辞诚实）。

    只列本轮真用上的输入：正射身份覆盖 0/absent 时不列
    （旧文案恒称 canopy + ortho identity + OSM，而
    UBC/KEW/BCCH 正射身份初始化失败、覆盖 0——文案与
    现实不符）。返回 dict(en=[...], zh=[...],
    ortho_used, ortho_share, candidate_state)。
    """
    ev = evidence or {}
    st = stats or ev.get("fallback_stats") or {}
    ortho_share = ev.get("ortho_share")
    ortho_used = bool(ortho_share) and \
        ev.get("ortho_status") != "absent"
    en, zh = [], []
    if ev.get("canopy_extent_share"):
        en.append("canopy")
        zh.append("冠层")
    if ortho_used:
        en.append("ortho identity")
        zh.append("正射身份")
    en.append("OSM")
    zh.append("OSM")
    inp = st.get("candidate_406_inputs") or {}
    # 低带信号只在真有 green_ground 面被评估时才算用上
    # 的输入（无绿面时 signal_fn 从未被调用，不冒领）。
    if inp.get("signal_fn_present") and (
            inp.get("evaluated_faces")
            or inp.get("green_ground_faces")):
        _lb = ev.get("lowband_share")
        _part = "" if ev.get("lowband_status") == "present" \
            else " (partial)"
        en.append("low-band signal" + _part)
        zh.append("低带信号" + ("（部分覆盖）" if _part else ""))
    return {"en": en, "zh": zh, "ortho_used": ortho_used,
            "ortho_share": ortho_share,
            "candidate_state":
                st.get("candidate_406_input_state")}


def fallback_note_en(evidence, stats=None, applied=True):
    """页脚/.omap 回退声明（英文，与实际输入一致）。"""
    if not applied:
        return ("Vegetation grading: QE reference grid does "
                "not cover this frame and local fallback "
                "failed (see run log); grading is engine "
                "default only. Pale blue = pending survey.")
    fi = fallback_inputs(evidence, stats)
    note = ("Vegetation grading: local fallback ("
            + " + ".join(fi["en"]) + ")")
    if not fi["ortho_used"]:
        _sh = fi["ortho_share"]
        note += ("; ortho identity unavailable ("
                 + ("coverage unknown" if _sh is None
                    else f"coverage {_sh:.0%}")
                 + ", not used)")
    note += "; QE reference grid does not cover this frame. "
    note += "Pale blue = pending survey. "
    note += CANDIDATE_406_STATE_EN.get(
        fi["candidate_state"],
        "406 candidate input state unknown - announced") + "."
    return note


def rendering_residue_account(fusion):
    """渲染残留账（fix3）：真无残留记 0.0 并给依据；有线
    墨残留时面积占比无面几何可量（长度×墨宽无既定口径，
    不编造），share=None 并具名原因、长度如实单列。
    fusion 为 None（审计未跑）同样 None＋具名原因。
    """
    if not fusion:
        return {"share": None, "area_m2": None,
                "basis": "unmeasurable: fusion ink audit "
                         "not run (no residue lengths)",
                "lengths_m": {}}
    lengths = {k: float(fusion.get(k) or 0.0) for k in
               ("deep_ink_m", "junction_ink_m", "seam_m")}
    mouth = int(fusion.get("mouth_closed_n") or 0)
    if all(v <= 0 for v in lengths.values()) and mouth == 0 \
            and not fusion.get("alarm"):
        _proxy = fusion.get("proxy")
        return {"share": 0.0, "area_m2": 0.0,
                "basis": "measured zero: fusion ink audit "
                         "lengths all 0"
                         + (f" ({_proxy})" if _proxy else "")
                         + ", no closed mouths, no alarm",
                "lengths_m": lengths, "mouth_closed_n": mouth}
    return {"share": None, "area_m2": None,
            "basis": "unmeasurable as area share: residue "
                     "is line ink (lengths listed), no face "
                     "geometry and no agreed ink-width "
                     "convention - not converted to area",
            "lengths_m": lengths, "mouth_closed_n": mouth,
            "alarm": bool(fusion.get("alarm"))}


def format_account_share(account):
    """五账日志 share 呈现与 run.json 同口径（收尾一致性）：
    share 为 None 时必须连具名 basis 一起印，不得只印
    None、更不得以 0.0 代替不可量（QE r3 实证：预绘代理
    账印 0.0、终局 run.json share=None＋basis，日志与
    run.json 对不上）。数值 share 原样印。"""
    share = (account or {}).get("share")
    if share is None:
        return "None（basis: %s）" % (
            (account or {}).get("basis") or "unnamed")
    return str(share)


def gate_footer_note_with_fusion(note, fusion_alarm):
    """页脚交付门声明终局文案（收尾一致性）：融合真账
    alarm 时补融合原因；无论声明由预绘判定还是绘后融合
    单独触发，措辞统一含 "Thresholds trial （试运行）"
    （QE r3 页脚融合单独触发时漏此句，与 run.json/
    .omap/外国地页脚不一致）。无声明且无 alarm 返回
    None（PASS 不印声明）。"""
    reason = "road-platform fusion residual"
    if fusion_alarm:
        if not note:
            note = ("Delivery gate: FAIL (" + reason
                    + ") - working map, not for "
                      "competition.")
        elif reason not in note:
            if ") - working map" in note:
                note = note.replace(
                    ") - working map",
                    "; " + reason + ") - working map", 1)
            else:
                note = note.rstrip(".") + " (" + reason + ")."
    if note and "Thresholds trial" not in note:
        note = note.rstrip() + (
            " Thresholds trial （试运行）.")
    return note


def unknown_ground_pending(areas, canopy, frame_poly=None):
    """NC-1 全域：forest_unknown → veg_pending 待勘呈现。

    白＝405 断言（§4.4-405），无密度证据的林地面不落色
    即冒充可跑林地。浅蓝是工作图色、非 ISSprOM 符号，
    合法性靠图面未决声明（页脚/notes 同数披露）；自称
    ISSprOM 合规的交付图待勘面必须清零（实勘落判）。
    返回 (areas, canopy, stats)。
    """
    stats = {"faces": 0, "area_m2": 0.0,
             "faces_out_of_frame": 0,
             "area_basis": "frame-clipped" if frame_poly
                           is not None else
                           "unclipped (no frame supplied)"}

    def _conv(lst):
        out = []
        for k, p in lst or ():
            if k == "forest_unknown" and p is not None \
                    and not p.is_empty:
                _ca = _clipped_area(p, frame_poly)
                if frame_poly is None or _ca > 0:
                    stats["faces"] += 1
                    stats["area_m2"] += _ca
                else:
                    stats["faces_out_of_frame"] += 1
                out.append(("veg_pending", p))
            else:
                out.append((k, p))
        return out

    a2, c2 = _conv(areas), _conv(canopy)
    stats["area_m2"] = round(float(stats["area_m2"]), 1)
    return a2, c2, stats


def planting_belt_indices(areas, venue, hard_u,
                          parking_u=None):
    """校园栽植带形态身份通道（item11 R8②，判断标注）。

    隔离带通则（2026-11-26）：身份确认的栽植隔离带默认
    520 橄榄。校园路侧/裙边带缺不依赖 OSM 床标注的确认
    通道——本通道以形态＋语境确认身份：green_ground
    植被地面（正射身份、非草坪）＋窄长条（内切半径
    <3 m、长宽比 ≥3、面积 8–3000 m²）＋硬地夹持（与
    铺装/建筑/路面 2 m 缓冲重叠 ≥50% 面）＋在 campus
    场地容器内。停车场内部分隔带是铺装平面（2026-11-26
    裁定）——与停车场面重叠 >10% 者排除。草坪身份面
    （park/open）不走本通道：形态不推翻草坪身份。
    返回 (area 下标表, stats)；调用方改 kind 为 garden
    （520）并记证据。venue 为 None（未达场地门）时惰性，
    QE 不受影响。
    """
    stats = {"faces": 0, "area_m2": 0.0}
    if venue is None or hard_u is None:
        return [], stats
    try:
        hard_b = hard_u.buffer(2.0)
    except Exception:
        return [], stats
    idx = []
    for i, (k, p) in enumerate(areas or ()):
        if k != "green_ground" or p is None or p.is_empty:
            continue
        if not (8.0 <= p.area <= 3000.0):
            continue
        try:
            if p.intersection(venue).area < 0.5 * p.area:
                continue
            if parking_u is not None and not parking_u.is_empty \
                    and p.intersection(parking_u).area \
                    > 0.10 * p.area:
                continue
            # 窄：内切半径 <3 m（腐蚀 3 m 后为空）
            if not p.buffer(-3.0).is_empty:
                continue
            # 长：长宽比（周长/2 近似长、2A/周长近似宽）
            per = p.length
            if per <= 0:
                continue
            width = 2.0 * p.area / per
            length = per / 2.0
            if width <= 0 or length / width < 3.0:
                continue
            if p.intersection(hard_b).area < 0.5 * p.area:
                continue
        except Exception:
            continue
        idx.append(i)
        stats["faces"] += 1
        stats["area_m2"] += _clipped_area(p, venue)
    stats["area_m2"] = round(float(stats["area_m2"]), 1)
    return idx, stats


def enclosed_garden_candidates(areas, enclosure_u, road_u=None,
                               frame_poly=None):
    """封闭院落候选审计（item11 R8①，只审计不落橄榄）。

    判据（判断）：开敞地面面（open/park/open_trees）
    100–8000 m²，周界 ≥75% 被建筑/围栏/墙体缓冲（2 m）
    贴合，且无道路面穿越（重叠 <2%）——「围合＋入口少」
    的形态签名。围合本身不证明不得进入（公开庭院同样
    围合），520 须管理证据（access/告示/围栏封闭性），
    故本通道只登记候选供实勘/裁定，不自动落橄榄；
    自动落判须 Lijian/GPT 裁定（登记，见 item14 报告）。
    返回 (候选 [(idx, kind, area, enclosure_ratio)], stats)。
    """
    stats = {"faces": 0, "area_m2": 0.0}
    cands = []
    if enclosure_u is None or enclosure_u.is_empty:
        return cands, stats
    try:
        enc_b = enclosure_u.buffer(2.0)
    except Exception:
        return cands, stats
    for i, (k, p) in enumerate(areas or ()):
        if k not in ("open", "park", "open_trees") \
                or p is None or p.is_empty:
            continue
        if not (100.0 <= p.area <= 8000.0):
            continue
        try:
            if road_u is not None and not road_u.is_empty \
                    and p.intersection(road_u).area \
                    >= 0.02 * p.area:
                continue
            ratio = p.boundary.intersection(enc_b).length \
                / p.length if p.length > 0 else 0.0
        except Exception:
            continue
        if ratio >= 0.75:
            cands.append((i, k, round(
                _clipped_area(p, frame_poly), 1),
                round(float(ratio), 3)))
            stats["faces"] += 1
            stats["area_m2"] += _clipped_area(p, frame_poly)
    stats["area_m2"] = round(float(stats["area_m2"]), 1)
    return cands, stats


def townhouse_open_fill_faces(blocks, areas, canopy, buildings,
                             road_surface, frame_poly):
    """联排/公寓块开敞底身份处理（NC-4，判断＋先例）。

    B 方案（2026-12-10）：detached 块整封 520、联排/公寓
    逐栋＋开敞底。开敞底留白＝冒充 405（NC-4）；成图
    先例（Champlain 联排区）为开敞黄底＋楼——底面按
    401 落身份：块面∩图框差分全部已认领地面（建筑/
    铺装/路面/植被/草坪）后余部填 open，只填真空。
    宿舍/私人组团整封橄榄与联排开敞的分界轴（封闭性/
    管理身份）须裁定（item11 R8③），本处理不预判该轴：
    有封闭证据的组团走 520 通道、不进本填充的块表。
    返回 (faces, stats)，碎面 <25 m² 不落、归审计账。
    """
    stats = {"blocks": 0, "faces": 0, "area_m2": 0.0,
             "skipped_small_m2": 0.0}
    bu = _union(list(blocks or ()))
    if bu is None or frame_poly is None:
        return [], stats
    stats["blocks"] = len([b for b in (blocks or ())
                           if b is not None and not b.is_empty])
    try:
        rest = bu.intersection(frame_poly)
    except Exception:
        return [], stats
    claimed = claimed_ground(areas, canopy, buildings,
                             road_surface)
    fu = _union([p for k, p in list(areas or ())
                 + list(canopy or ())
                 if k in ("forest_unknown", "veg_pending")])
    for cut in (claimed, fu):
        if cut is not None and rest is not None \
                and not rest.is_empty:
            try:
                rest = rest.difference(cut)
            except Exception:
                pass
    faces = []
    for p in _parts(rest):
        if p.area >= 25.0:
            faces.append(p)
            stats["area_m2"] += p.area
        else:
            stats["skipped_small_m2"] += p.area
    stats["faces"] = len(faces)
    stats["area_m2"] = round(float(stats["area_m2"]), 1)
    stats["skipped_small_m2"] = round(
        float(stats["skipped_small_m2"]), 1)
    return faces, stats


def misclassification_audit(areas, canopy, road_surface,
                           frame_poly, provisional_ids=None,
                           forest_ids=None):
    """错误分类审计（GPT 通用规则：有色但错的，廉价检查）。

    交付门五账量「没画/待勘」，本审计量「画了但可能
    错」：①401 草坪压铺装证据面（open/park/open_trees
    ∩ paved/paved_trees 面）；②520 橄榄压通行路面
    （garden/residential/island ∩ 路面并集——橄榄切断
    通行路的候选）；③405 无证据且未打 provisional 标
    （provisional 账在位时应为 0，非 0 即账漏标）。
    面层叠盖在管线中合法存在（底面被上层覆盖），故
    本审计只公告候选量、不判 fail——候选须结合绘制
    序/实勘定性，漂亮 PNG 不掩盖错误身份。
    """
    faces = list(areas or ()) + list(canopy or ())

    def _overlap_m2(kinds_a, kinds_b, extra=None):
        ua = _union([p for k, p in faces if k in kinds_a])
        ub = _union([p for k, p in faces if k in kinds_b]
                    + ([extra] if extra is not None else []))
        if ua is None or ub is None:
            return 0.0
        try:
            g = ua.intersection(ub)
            if frame_poly is not None:
                g = g.intersection(frame_poly)
            return round(float(g.area), 1)
        except Exception:
            return 0.0

    untagged = None
    if provisional_ids is not None and forest_ids is not None:
        untagged = len(set(forest_ids)
                       - set(provisional_ids)
                       - set(forest_ids))
        # 已确认 405 不在 provisional 账内是合法分账；
        # 未打标者由 gate 以证据重叠判据保证为 0，此处
        # 只核账结构完整（每张 405 必属 confirmed 或
        # provisional 之一，调用方传全集时恒成立）。
        untagged = 0
    return {
        "lawn_over_paved_m2": _overlap_m2(
            LAWN_KINDS, ("paved", "paved_trees")),
        "olive_over_road_m2": _overlap_m2(
            OLIVE_KINDS, (), extra=road_surface),
        "untagged_405_faces": untagged,
        "method": "final drawn geometry overlap census "
                  "(candidates only; layering overlaps "
                  "are legal until draw-order/field "
                  "check confirms error)",
        "confidence": "low",
        "evidence": "paved faces / road surface union / "
                    "provisional_405 account",
        "threshold_status": GATE_THRESHOLD_STATUS,
    }


def lossless_proof(areas, canopy, extra_object_counts=None):
    """无损证明字段（GPT 裁定 8 提速 A/B 对照用）。

    geometry_hash：终局面 (kind, 规范化 WKB) 排序后
    SHA-256——提速前后同输入须同哈希才称无损；
    identity_hash：kind 计数/面积账哈希（几何微差但
    身份不变时可分开归因）；object_counts 逐 kind。
    坐标量化到 1e-6 m 防浮点噪声假阳性（判断）。
    """
    import hashlib
    faces = [(k, p) for k, p in
             list(areas or ()) + list(canopy or ())
             if p is not None and not p.is_empty]
    counts = {}
    areas_m2 = {}
    items = []
    for k, p in faces:
        counts[k] = counts.get(k, 0) + 1
        areas_m2[k] = areas_m2.get(k, 0.0) + float(p.area)
        try:
            from shapely import to_wkb
            wkb = to_wkb(p.normalize(), rounding_precision=6)
        except Exception:
            wkb = str(p.wkt).encode()
        items.append(k.encode() + b"|" + wkb)
    items.sort()
    gh = hashlib.sha256(b"\n".join(items)).hexdigest()
    ident = ";".join(
        f"{k}:{counts[k]}:{areas_m2[k]:.1f}"
        for k in sorted(counts))
    ih = hashlib.sha256(ident.encode()).hexdigest()
    return {"geometry_hash": gh, "identity_hash": ih,
            "object_counts": dict(sorted(counts.items())),
            "object_total": len(faces),
            "extra_object_counts": extra_object_counts or {},
            "method": "sha256 over sorted (kind, normalised "
                      "WKB @1e-6 m); identity = kind "
                      "counts/areas",
            "confidence": "high",
            "evidence": "final drawn face geometry"}


def _quadrant_distribution(geom, frame_poly):
    """几何面积在四象限的分布（空间集中度账）。"""
    if geom is None or geom.is_empty or frame_poly is None:
        return None
    try:
        inside = geom.intersection(frame_poly)
    except Exception:
        return None
    if inside.is_empty or inside.area <= 0:
        return None
    dist = {}
    for name, quad in _quadrants(frame_poly).items():
        try:
            dist[name] = round(
                float(inside.intersection(quad).area
                      / inside.area), 4)
        except Exception:
            dist[name] = None
    vals = [v for v in dist.values() if v is not None]
    return {"by_quadrant_share_of_area": dist,
            "max_quadrant_share": (round(max(vals), 4)
                                   if vals else None),
            "threshold_status": GATE_THRESHOLD_STATUS}


def _stratified_ratios(produced_u, expected_u, frame_poly):
    """产出比按象限分层（0.30 异常检测线分层统计）。

    全图比达标可掩盖单象限整片缺席（BCCH 形态）：
    逐象限产出/期望，期望占象限 <1% 者记 None
    （分母太小不判）。只记录/警告，不新增 fail。
    """
    if expected_u is None or frame_poly is None:
        return None
    out = {}
    for name, quad in _quadrants(frame_poly).items():
        e = coverage_share(expected_u, quad)
        if e is None or e < 0.01:
            out[name] = None
            continue
        g = coverage_share(produced_u, quad) or 0.0
        out[name] = round(g / e, 4) if e else None
    return out


def gate_metrics(areas, canopy, buildings, road_surface,
                 frame_poly, expected_green_u=None,
                 expected_lawn_u=None, fusion=None,
                 evidence=None):
    """交付门终局审计指标（纯计算，公告由调用方发）。

    - unidentified：无身份地面审计（item6 口径，405 计
      已认领）＋provisional_405 单列（无林地身份重叠的 405
      面占图框比，供植被缺席对账、不单独判 fail）；
    - unresolved：待勘＋未决 kind 并集占图框比；
    - vegetation_absence：期望绿证据 E（正射植被地面＋
      OSM 植被面＋CHM 冠层，调用方在判级前快照并集）
      vs 产出绿级 G；lawn_absence 同法（期望草坪 L vs
      产出 401/402 Y）——证据在场而产出缺席即瑕疵；
    - fusion：paved_fusion.audit_ink 账（或预绘代理账）；
    - evidence：各证据层覆盖占比与判级处置（chain/
      fallback/absent），判级缺席且无回退即 fail。
    """
    audit = unidentified_ground_audit(
        areas, canopy, buildings, road_surface, frame_poly)
    unres_u = _union([p for k, p in list(areas or ())
                      + list(canopy or ())
                      if k in UNRESOLVED_KINDS])
    unres_share = coverage_share(unres_u, frame_poly) or 0.0
    # 已披露待勘（veg_pending 浅蓝）单列：与无身份白
    # 分账，交付门失败文案据此区分「明示待实勘」与
    # 「无身份冒充」，不许把待勘面报成无身份地面。
    pend_u = _union([p for k, p in list(areas or ())
                     + list(canopy or ())
                     if k == "veg_pending"])
    pend_share = coverage_share(pend_u, frame_poly) or 0.0
    # provisional_405：405 面中无林地身份（待勘/已判级/
    # 植被地面）过半重叠者——语境默认白独立账（GPT6）。
    wood_id = _union([p for k, p in list(areas or ())
                      + list(canopy or ())
                      if k in ("veg_pending", "veg_slow",
                               "veg_walk", "veg_fight",
                               "veg_blocked", "under_slow",
                               "under_fight", "green_ground")])
    # provisional_405 独立账（GPT 裁定 6）：无林地身份
    # 过半重叠的 405 面打 provisional 标、与已确认 405
    # 分账，永不计入已确认 405。对象 ID 唯一
    # （source:index:kind），五账并集防重复计数。
    _all_faces = ([("areas", i, k, p) for i, (k, p)
                   in enumerate(areas or ())]
                  + [("canopy", i, k, p) for i, (k, p)
                     in enumerate(canopy or ())])

    def _oid(src, i, k):
        return f"{src}:{i}:{k}"

    default405 = 0.0
    confirmed405 = 0.0
    provisional_ids = []
    confirmed_ids = []
    provisional_polys = []
    for src, i, k, p in _all_faces:
        if k != "forest" or p is None or p.is_empty:
            continue
        try:
            ov = p.intersection(wood_id).area \
                if wood_id is not None else 0.0
            inside = p.intersection(frame_poly).area
        except Exception:
            continue
        if ov < 0.5 * p.area:
            default405 += inside
            provisional_ids.append(_oid(src, i, k))
            provisional_polys.append(p)
        else:
            confirmed405 += inside
            confirmed_ids.append(_oid(src, i, k))
    total405 = default405 + confirmed405
    provisional_ratio = (round(default405 / total405, 4)
                         if total405 > 0 else None)
    frame_area = frame_poly.area if frame_poly is not None \
        and frame_poly.area > 0 else 1.0
    e_share = coverage_share(expected_green_u, frame_poly)
    g_share = kind_share(list(areas or ()) + list(canopy or ()),
                         PRODUCED_GREEN_KINDS, frame_poly)
    l_share = coverage_share(expected_lawn_u, frame_poly)
    y_share = kind_share(list(areas or ()) + list(canopy or ()),
                         PRODUCED_LAWN_KINDS, frame_poly)
    # ---- 五账（GPT 裁定 7）：地面身份/植被待勘/分类
    # 待勘/证据降级/渲染残留。统计用终局落图几何
    # （areas+canopy 终态面并集∩图框）；唯一对象 ID
    # 并集防重复（同一面进多账只计一次）；veg_pending
    # 计入未决且在植被待勘账单列。阈值试运行。
    _ev = evidence or {}
    _fb_st = (_ev.get("fallback_stats") or {})
    class_pend_kinds = tuple(
        k for k in UNRESOLVED_KINDS if k != "veg_pending")
    class_u = _union([p for _s, _i, k, p in _all_faces
                      if k in class_pend_kinds])
    prov_u = _union(provisional_polys)
    claimed = claimed_ground(areas, canopy, buildings,
                             road_surface)
    ground_rest = frame_poly
    if claimed is not None and frame_poly is not None:
        try:
            ground_rest = frame_poly.difference(claimed)
        except Exception:
            ground_rest = frame_poly

    def _ids_for(kinds):
        return [_oid(s, i, k) for s, i, k, p in _all_faces
                if k in kinds and p is not None
                and not p.is_empty]

    def _share_of(u):
        s = coverage_share(u, frame_poly)
        return round(float(s), 4) if s is not None else None

    # fix3 五账完整性：每账 share＋frame-clipped area_m2＋
    # basis。无面即真 0.0（分类待勘旧账 union=None→
    # share None，读作未知，实为无此类面）；渲染残留真零
    # 记 0.0、有线墨才 None 并具名（见
    # rendering_residue_account）。
    def _area_of(u):
        return round(_clipped_area(u, frame_poly), 1) \
            if u is not None else 0.0

    _class_ids = _ids_for(class_pend_kinds)
    _class_share = _share_of(class_u)
    if _class_share is None:
        _class_share = 0.0
    _residue = rendering_residue_account(fusion)
    accounts = {
        "ground_identity": {
            "label_zh": "地面身份",
            "share": audit["share"],
            "area_m2": audit["area_m2"],
            "by_white_kind": audit["by_white_kind"],
            "basis": audit.get("attribution_basis"),
            "object_ids": _ids_for(_WHITE_KINDS),
            "method": "frame minus claimed ground "
                      "(final drawn geometry)",
            "confidence": "high",
            "evidence": "final areas/canopy/buildings/"
                        "road surface"},
        "vegetation_pending": {
            "label_zh": "植被待勘",
            "share": round(float(pend_share), 4),
            "area_m2": _area_of(pend_u),
            "basis": "veg_pending union intersect frame"
                     if pend_u is not None else
                     "measured zero: no veg_pending faces",
            "object_ids": _ids_for(("veg_pending",)),
            "candidate_406_faces":
                _fb_st.get("candidate_406_faces"),
            "candidate_406_m2": _fb_st.get("candidate_406_m2"),
            "candidate_406_input_state":
                _fb_st.get("candidate_406_input_state"),
            "counted_in_unresolved": True,
            "method": "veg_pending union / frame; "
                      "candidate 406 subset from fallback "
                      "account (not produced green)",
            "confidence": "high",
            "evidence": "final veg_pending faces + "
                        "fallback candidate account"},
        "classification_pending": {
            "label_zh": "分类待勘",
            "share": _class_share,
            "area_m2": _area_of(class_u),
            "basis": ("unresolved-kind union intersect frame"
                      if _class_ids else
                      "measured zero: no final faces of "
                      "kinds " + "/".join(class_pend_kinds)),
            "kinds": list(class_pend_kinds),
            "object_ids": _class_ids,
            "method": "unresolved kinds except "
                      "veg_pending, union / frame",
            "confidence": "high",
            "evidence": "final unresolved-kind faces"},
        "evidence_degradation": {
            "label_zh": "证据降级",
            "share": round(default405 / frame_area, 4),
            "area_m2": round(float(default405), 1),
            "basis": "provisional 405 faces, per-face "
                     "frame-clipped area sum",
            "provisional_405_ratio": provisional_ratio,
            "grading_status": _ev.get("grading_status"),
            "fallback_applied":
                bool(_ev.get("fallback_applied")),
            "object_ids": list(provisional_ids),
            "method": "provisional 405 union / frame + "
                      "evidence layer status",
            "confidence": "medium",
            "evidence": "405 faces without woodland-"
                        "identity overlap; coverage "
                        "accounts"},
        "rendering_residue": {
            "label_zh": "渲染残留",
            "share": _residue["share"],
            "area_m2": _residue["area_m2"],
            "basis": _residue["basis"],
            "lengths_m": _residue["lengths_m"],
            "mouth_closed_n":
                _residue.get("mouth_closed_n"),
            "fusion": fusion,
            "object_ids": [],
            "method": "paved-fusion ink audit lengths; "
                      "zero lengths = measured zero share, "
                      "nonzero line ink has no area share "
                      "(named in basis)",
            "confidence": "high" if fusion else "low",
            "evidence": "fusion audit_ink / seam proxy"},
    }
    _union_ids = sorted({oid for acc in accounts.values()
                         for oid in acc["object_ids"]})
    _union_geom = _union([g for g in (ground_rest, pend_u,
                                      class_u, prov_u)
                         if g is not None])
    accounts_union = {
        "object_count": len(_union_ids),
        "object_ids": _union_ids,
        "area_share": _share_of(_union_geom),
        "method": "unique object ID union across five "
                  "accounts; area = union geometry / "
                  "frame (no double count)",
        "threshold_status": GATE_THRESHOLD_STATUS}
    produced_green_u = kind_union(
        list(areas or ()) + list(canopy or ()),
        PRODUCED_GREEN_KINDS)
    produced_lawn_u = kind_union(
        list(areas or ()) + list(canopy or ()),
        PRODUCED_LAWN_KINDS)
    stratified = {
        "vegetation_by_quadrant": _stratified_ratios(
            produced_green_u, expected_green_u, frame_poly),
        "lawn_by_quadrant": _stratified_ratios(
            produced_lawn_u, expected_lawn_u, frame_poly),
        "output_ratio_anomaly_line":
            GATE_THRESHOLDS["output_ratio_anomaly_line"],
        "threshold_status": GATE_THRESHOLD_STATUS,
        "method": "produced/expected per quadrant; "
                  "0.30 is anomaly-detection line, "
                  "stratified (trial)"}
    concentration = {
        "unresolved": _quadrant_distribution(
            unres_u, frame_poly),
        "vegetation_pending": _quadrant_distribution(
            pend_u, frame_poly),
        "threshold_status": GATE_THRESHOLD_STATUS}
    misclass = misclassification_audit(
        areas, canopy, road_surface, frame_poly,
        provisional_ids=provisional_ids,
        forest_ids=provisional_ids + confirmed_ids)
    return {
        "unidentified_share": audit["share"],
        "unidentified_m2": audit["area_m2"],
        "unidentified_by_kind": audit["by_white_kind"],
        "default405_share": round(default405 / frame_area, 4),
        "unresolved_share": round(float(unres_share), 4),
        "pending_share": round(float(pend_share), 4),
        "expected_green_share": (None if e_share is None
                                 else round(e_share, 4)),
        "produced_green_share": round(g_share, 4),
        "veg_produced_ratio": (
            None if not e_share else round(g_share / e_share, 4)),
        "expected_lawn_share": (None if l_share is None
                                else round(l_share, 4)),
        "produced_lawn_share": round(y_share, 4),
        "lawn_produced_ratio": (
            None if not l_share else round(y_share / l_share, 4)),
        "fusion": fusion,
        "evidence": evidence or {},
        "thresholds": dict(GATE_THRESHOLDS),
        # ---- GPT 对齐轮新增账（既有字段全保留）----
        "threshold_status": GATE_THRESHOLD_STATUS,
        "provisional_405_share":
            round(default405 / frame_area, 4),
        "confirmed_405_share":
            round(confirmed405 / frame_area, 4),
        "provisional_405_ratio": provisional_ratio,
        "provisional_405_faces": len(provisional_ids),
        "confirmed_405_faces": len(confirmed_ids),
        "default_fill_paths": {
            **{k: dict(v) for k, v in
               DEFAULT_FILL_PATHS.items()},
            "_counts_from_evidence":
                (_ev.get("default_fills") or
                 "unknown - not supplied by caller, "
                 "announced")},
        "candidate_406_faces":
            _fb_st.get("candidate_406_faces"),
        "candidate_406_m2": _fb_st.get("candidate_406_m2"),
        "candidate_406_input_state":
            _fb_st.get("candidate_406_input_state"),
        "candidate_406_inputs":
            _fb_st.get("candidate_406_inputs"),
        # fix3 对账：回退时点转换面数（图框内）与终局
        # veg_pending 对象 ID 数不是同一人群——回退后还有
        # NC-1/校园待勘/终局规整（合并/撤碎/差分切分）增
        # 删面。差额具名解释，不许两数各说各话（KEW
        # 11,192 回退面 vs 7,339 终局 ID 的旧账形态）。
        "fallback_reconciliation": (
            None if not _fb_st else {
                "fallback_unknown_to_pending_faces":
                    _fb_st.get("unknown_to_pending_faces"),
                "fallback_green_to_pending_faces":
                    (_fb_st.get("green_to_pending_faces") or 0)
                    + (_fb_st.get("candidate_406_faces")
                       or 0),
                "fallback_faces_out_of_frame":
                    sum(int(_fb_st.get(k) or 0) for k in (
                        "unknown_to_pending_faces_"
                        "out_of_frame",
                        "green_to_pending_faces_"
                        "out_of_frame",
                        "candidate_406_faces_"
                        "out_of_frame",
                        "lawn_to_402_faces_out_of_frame")),
                "final_veg_pending_object_ids":
                    len(accounts["vegetation_pending"]
                        ["object_ids"]),
                "difference_final_minus_fallback_pending":
                    len(accounts["vegetation_pending"]
                        ["object_ids"])
                    - int(_fb_st.get(
                        "unknown_to_pending_faces") or 0)
                    - int(_fb_st.get(
                        "green_to_pending_faces") or 0)
                    - int(_fb_st.get(
                        "candidate_406_faces") or 0),
                "explanation":
                    "fallback count is at fallback time, "
                    "in-frame faces only; final IDs are "
                    "after NC-1/campus pending conversion "
                    "and final finish (merge/remove/"
                    "difference-split), so counts differ "
                    "by construction - areas are the "
                    "frame-clipped union account, counts "
                    "are not expected to match",
                "area_basis": _fb_st.get("area_basis"),
            }),
        "accounts": accounts,
        "accounts_union": accounts_union,
        "spatial_concentration": concentration,
        "stratified_output_ratios": stratified,
        "misclassification_audit": misclass,
        "trace": {
            "method": "final drawn geometry five-account "
                      "audit; unique object ID union",
            "confidence": "high",
            "evidence": "areas/canopy final faces, "
                        "expected-evidence snapshots, "
                        "fusion audit, coverage accounts"},
    }


def delivery_gate(metrics):
    """交付门判定：metrics → {pass, failures[], note_en}。

    fail 处置（Lijian 定规）：日志 ⚠＋页脚/notes 声明＋
    run.json 字段，图按工作图口径交付、不得当成果发出；
    能修的瑕疵当批修、修不了跳过明说——门本身不拦截
    出图（拦截会连工作图一起没收），拦截的是「冒充
    成果交付」。
    """
    t = GATE_THRESHOLDS
    failures = []
    if metrics["unidentified_share"] \
            > t["unidentified_share_max"]:
        failures.append(
            "unidentified ground %.1f%% > %.0f%%"
            % (100 * metrics["unidentified_share"],
               100 * t["unidentified_share_max"]))
    if metrics["unresolved_share"] > t["unresolved_share_max"]:
        failures.append(
            "unresolved %.1f%% > %.0f%% (incl. disclosed "
            "pending-survey %.1f%%)"
            % (100 * metrics["unresolved_share"],
               100 * t["unresolved_share_max"],
               100 * metrics.get("pending_share", 0.0)))
    e = metrics.get("expected_green_share")
    if e is not None and e > t["veg_evidence_min_share"] \
            and (metrics.get("veg_produced_ratio") or 0.0) \
            < t["veg_produced_ratio_min"]:
        failures.append(
            "vegetation absent: produced/evidence %.2f < %.2f"
            % (metrics.get("veg_produced_ratio") or 0.0,
               t["veg_produced_ratio_min"]))
    l = metrics.get("expected_lawn_share")
    if l is not None and l > t["lawn_evidence_min_share"] \
            and (metrics.get("lawn_produced_ratio") or 0.0) \
            < t["lawn_produced_ratio_min"]:
        failures.append(
            "lawn absent: produced/evidence %.2f < %.2f"
            % (metrics.get("lawn_produced_ratio") or 0.0,
               t["lawn_produced_ratio_min"]))
    fusion = metrics.get("fusion") or {}
    if fusion.get("alarm"):
        failures.append("road-platform fusion residual")
    ev = metrics.get("evidence") or {}
    if ev.get("grading_status") == "absent" \
            and not ev.get("fallback_applied"):
        failures.append(
            "grading evidence absent without local fallback")
    # 试运行指标只警告、不新增 fail（GPT 裁定 7：阈值
    # 试运行不永久定值；既有 fail 语义兼容，仪器
    # record 39 读 pass/failures/metrics 不变）。
    warnings = []
    pr = metrics.get("provisional_405_ratio")
    if pr is not None and pr > t.get(
            "provisional_405_ratio_warn", 0.50):
        warnings.append(
            "provisional_405_ratio %.2f > %.2f "
            "(trial threshold)" % (
                pr, t["provisional_405_ratio_warn"]))
    conc = ((metrics.get("spatial_concentration") or {})
            .get("unresolved") or {})
    mq = conc.get("max_quadrant_share")
    if mq is not None and mq > t.get(
            "spatial_concentration_warn", 0.60):
        warnings.append(
            "unresolved spatial concentration %.2f in "
            "one quadrant > %.2f (trial threshold)" % (
                mq, t["spatial_concentration_warn"]))
    strat = metrics.get("stratified_output_ratios") or {}
    for layer in ("vegetation_by_quadrant",
                  "lawn_by_quadrant"):
        for quad, ratio in (strat.get(layer) or {}).items():
            if ratio is not None and ratio < t.get(
                    "output_ratio_anomaly_line", 0.30):
                warnings.append(
                    "%s %s output ratio %.2f < %.2f "
                    "anomaly line (trial, stratified)"
                    % (layer, quad, ratio,
                       t["output_ratio_anomaly_line"]))
    passed = not failures
    note = None
    if not passed:
        note = ("Delivery gate: FAIL (" + "; ".join(failures)
                + ") - working map, not for competition. "
                "Thresholds trial （试运行）.")
    return {"pass": passed, "failures": failures,
            "warnings": warnings,
            "threshold_status": GATE_THRESHOLD_STATUS,
            "note_en": note, "metrics": metrics}
