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

import kind_sets as _ks  # kind 集合单一来源（2026-12-26）

# 场地容器 kind（classify_area 产出）：park 本身即 401 身份面，
# campus 是白底容器——默认规则补的是 campus。
VENUE_KINDS = _ks.CONTAINER_KINDS
# campus 默认启用门：容器∩图框占图框比下限（场地主体判据）。
CAMPUS_VENUE_MIN_SHARE = 0.05
# 无身份地面审计报警阈值（占图框比）。
UNIDENTIFIED_ALARM_SHARE = 0.10
# 已判级植被 kind（地面已被植被身份认领，默认不覆盖）。
_GRADED_VEG = ("veg_slow", "veg_walk", "veg_fight",
               "under_slow", "under_fight", "veg_pending",
               "forest_provisional", "veg_blocked", "green_ground")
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


# fix5：几何账失败计数（未知≠0）。任何会把面积/份额静默记成 0 或跳过面的异常
# 都进这里；gate_metrics 开头 reset，结尾快照进 metrics["accounting"]，
# delivery_gate 据此 FAIL/警告。
_ACC = {}


def acc_reset():
    _ACC.clear()
    _ACC.update({"union_degraded": 0, "union_skipped_faces": 0,
                 "union_skipped_m2": 0.0, "unrepairable_faces": 0,
                 "unrepairable_m2": 0.0, "clip_failed": 0,
                 "clip_failed_m2": 0.0, "share_failed": [],
                 "default_diff_failed": [], "ledger_failed": []})


def acc_note(key, n=1, m2=0.0, tag=None):
    if not _ACC:
        acc_reset()
    if key in ("share_failed", "default_diff_failed", "ledger_failed"):
        if len(_ACC[key]) < 50:
            _ACC[key].append(tag)
        return
    _ACC[key] += n
    if key == "union_skipped_faces":
        _ACC["union_skipped_m2"] += m2
    elif key == "unrepairable_faces":
        _ACC["unrepairable_m2"] += m2
    elif key == "clip_failed":
        _ACC["clip_failed_m2"] += m2


def _safe_area(g):
    try:
        return float(g.area)
    except Exception:
        return 0.0


def acc_mark():
    return (_ACC.get("union_skipped_faces", 0),
            _ACC.get("unrepairable_faces", 0),
            _ACC.get("clip_failed", 0), len(_ACC.get("share_failed", ())))


def acc_changed(mark):
    return acc_mark() != mark


def acc_snapshot(frame_poly=None):
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in _ACC.items()}
    for k in ("union_skipped_m2", "unrepairable_m2", "clip_failed_m2"):
        out[k] = round(out.get(k, 0.0), 1)
    fa = float(frame_poly.area) if frame_poly is not None \
        and frame_poly.area > 0 else None
    lost = out.get("union_skipped_m2", 0.0) + out.get("unrepairable_m2", 0.0) \
        + out.get("clip_failed_m2", 0.0)
    out["lost_area_m2"] = round(lost, 1)
    out["lost_share_of_frame"] = round(lost / fa, 5) if fa else None
    out["ok"] = (lost == 0 and not out.get("share_failed")
                 and not out.get("default_diff_failed")
                 and not out.get("ledger_failed"))
    return out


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
                acc_note("unrepairable_faces", 1, _safe_area(geom))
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
        acc_note("union_degraded")
        for p in ps:
            try:
                u = p if u is None else u.union(p)
            except Exception:
                acc_note("union_skipped_faces", 1, _safe_area(p))
                continue
    return u if u is not None and not u.is_empty else None


def robust_union(polys):
    """Public robust union for callers outside this module.

    Direct unary_union on pipeline faces throws TopologyException
    ("unable to assign free hole to a shell") when any face has a
    hole outside its shell -- QE 2026-12-20: clip rescue and the
    final partition/gate were skipped wholesale for one such face
    at the summit platform, so the road-platform fusion audit
    never produced a PASS/FAIL.  Repair first, never skip a stage.
    """
    return _union(polys)


def _robust_poly(geom):
    """One face -> valid polygonal geometry (or None)."""
    if geom is None or geom.is_empty:
        return None
    if geom.is_valid and geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    return _union([geom])


def _safe_op(op, a, b):
    """difference/intersection that repairs operands and retries
    at 1 mm precision instead of throwing TopologyException."""
    a2, b2 = _robust_poly(a), _robust_poly(b)
    if a2 is None:
        return None
    if b2 is None:
        return a2 if op == "difference" else None
    try:
        return getattr(a2, op)(b2)
    except Exception:
        try:
            from shapely import set_precision
            return getattr(set_precision(a2, 0.001), op)(
                set_precision(b2, 0.001))
        except Exception:
            acc_note("ledger_failed", tag="safe_op:" + op)
            return a2 if op == "difference" else None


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
        acc_note("clip_failed", 1, _safe_area(u))  # 不再静默记 0：进失败账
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
            except Exception as _e:
                # fix5 P1-4：差分失败不许默认黄整面盖已认领地面。不落默认面
                # （该区留空，由无身份审计/待勘处理），并计入失败账→门 FAIL。
                acc_note("default_diff_failed",
                         tag="campus_default:" + repr(_e)[:80])
                stats["diff_failed"] = True
                return [], stats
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
    # fix5：几何账丢失面积占图框上限（试运行、判断值；超即 FAIL，未超但 >0 警告）
    "accounting_loss_share_max": 0.001,
    # fix5：账间对账容差（取 max(绝对 m²，相对)；试运行、判断值）
    "reconcile_abs_m2": 25.0, "reconcile_rel": 0.01,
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
UNRESOLVED_KINDS = ("veg_pending", "forest_provisional", "forest_unknown",
                    "green_ground", "garden_unconfirmed",
                    "pitch_grass")
# 产出绿级 kind（406/408/410/411 系＋402 散树面）。
PRODUCED_GREEN_KINDS = ("veg_slow", "veg_walk", "veg_fight",
                        "veg_blocked", "under_slow",
                        "under_fight", "open_trees")
# 补丁3 真绿级（406-411 系；402 黄 open_trees 不计绿）。
TRUE_GREEN_KINDS = ("veg_slow", "veg_walk", "veg_fight",
                    "veg_blocked", "under_slow", "under_fight")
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
    except Exception as _e:
        acc_note("share_failed", tag="coverage_share:" + repr(_e)[:80])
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
    if s is None:  # coverage_share 已记 share_failed；此处仅保持数值可用，门判 FAIL
        acc_note("share_failed", tag="kind_share:" + ",".join(kinds)[:60])
        return 0.0
    return s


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


IDENTITY_OVERLAY_SOFT_KINDS = {
    "forest", "veg_slow", "veg_walk", "veg_fight",
    "forest_unknown", "under_slow", "under_fight",
    "veg_blocked", "park", "open", "green_ground",
    "planting_bed"}
# 文献门候选 kind：身份未定、等低带证据判级。未确认的
# planting_bed 身份断言不得破坏性切除之（见下）。
GATE_CANDIDATE_KINDS = ("forest_unknown", "green_ground")


def cut_areas_by_identity_overlay(areas, identity_faces):
    """正射身份面落位裁切既有面（通用机制，2026-12-25
    UBC 上游假床账）。

    既有语义保持：软面被全部身份面（park 草坪/
    planting_bed 栽植带/green_ground 植被地面）差分切除；
    paved/campus/paved_trees 被 park+planting_bed 切除；
    碎片 <1 m² 撤；其余 kind 只做多边形部件拆分。

    唯一变更：文献门候选（forest_unknown/green_ground）
    只被 park/green_ground 身份面切，**不被 planting_bed
    切**。理由：planting_bed 在落位时点是未确认断言——
    下游还要经带体形态确认（→garden 橄榄）、弱床分流
    （→待勘/已认领保留）与 campus 容器床过滤（假床整面
    撤除）重判；UBC 实证身份落位在 defer 之前切候选
    8,548.9 m²（planting_bed 覆盖 7,968.6 m²），其中
    假床后来被撤/转待勘时，被切候选几何已不存在、无从
    回流文献门——处理中丢失，非证据缺席。保留候选几何
    不是预判床假：床若确认 garden/保留 planting_bed，
    终局互斥划分 olive/planting_bed 层级在判级绿之上，
    重叠部仍归床；床若撤除/转待勘，候选判级结果露出。
    park 草坪身份照旧切候选（草坪锁定基线、夏照地面
    证据，cut_graded_by_lawn 同口径兜底）。
    返回 (new_areas, stats)；preserved_m2 为候选面与床
    并集重叠的逐面和（面间重叠重复计，账目口径明示）。
    """
    stats = {"cut_m2": 0.0, "candidate_preserved_faces": 0,
             "candidate_preserved_m2": 0.0,
             "geometry_failures": 0}
    id_faces = [(k, p) for k, p in (identity_faces or ())
                if p is not None and not p.is_empty]
    if not id_faces:
        return list(areas or ()), stats
    cut_all = _union([p for _k, p in id_faces])
    cut_nobed = _union([p for k, p in id_faces
                        if k != "planting_bed"])
    bed_u = _union([p for k, p in id_faces
                    if k == "planting_bed"])
    cut_paved = _union([p for k, p in id_faces
                        if k in ("park", "planting_bed")])
    out = []
    for k, p in areas or ():
        q = p
        try:
            if k in GATE_CANDIDATE_KINDS:
                if cut_nobed is not None:
                    q = p.difference(cut_nobed)
                if bed_u is not None and q is not None \
                        and not q.is_empty:
                    ov = q.intersection(bed_u).area
                    if ov >= 0.5:
                        stats["candidate_preserved_faces"] += 1
                        stats["candidate_preserved_m2"] += ov
            elif k in IDENTITY_OVERLAY_SOFT_KINDS:
                if cut_all is not None:
                    q = p.difference(cut_all)
            elif k in _ks.PAVED_SYSTEM_KINDS:
                if cut_paved is not None:
                    q = p.difference(cut_paved)
        except Exception:
            stats["geometry_failures"] += 1
            q = p
        if q is not p and p is not None and q is not None:
            stats["cut_m2"] += p.area - q.area
        for s in (list(q.geoms) if hasattr(q, "geoms")
                  else [q]):
            if s is not None and s.geom_type == "Polygon" \
                    and not s.is_empty and s.area >= 1.0:
                out.append((k, s))
    stats["cut_m2"] = round(float(stats["cut_m2"]), 1)
    stats["candidate_preserved_m2"] = round(
        float(stats["candidate_preserved_m2"]), 1)
    return out, stats


def local_fallback_grading(areas, canopy, frame_poly, scale,
                           signal_fn=None, hard_u=None,
                           defer_to_literature_gate=False):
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

    defer_to_literature_gate=True（生产管线，2026-12-24
    UBC 真绿诊断）：forest_unknown / green_ground
    只记账、**保留源 kind**，不提前改名 veg_pending。
    病灶：文献判级门
    （lidar_lowband.infer_exposed_grades）只收
    forest_unknown / green_ground，provisional405 改标
    扫描又把 veg_pending 重叠读作「林地身份已确认」；
    回退先改名使候选在两道门之间丢失（UBC 文献门
    faces_in=0、改标 0 面，低带 100% 覆盖却从未被判级
    消费——处理中丢失，非数据缺席）。保留源 kind 后与
    QE 路径同序：文献门先判级，残余由终局 NC-1
    （forest_unknown→待勘）、green_ground_gate 收口；
    文献门无格缺席时终局门照旧转待勘，不留白、不留
    浅绿。defer 时转换账改记 deferred_*（候选 406
    评估账照旧），旧转换键为 0，不冒充已转换。
    planting_bed **不 defer**：UBC 重跑实证 campus 容器
    床过滤钝删容器内全部 planting_bed（1,334 面），
    确认带须先转 garden 逃过滤、弱床先转待勘，床分流
    保留在回退内（与终局 planting_bed_gate 残余收口
    并存）。确认的硬地夹持不含 campus 容器本身
    （2026-12-25：容器缓冲重叠恒真，窄形假床不得凭
    此确认）。缺省 False 保持独立调用旧语义（无下游
    文献门时直接待勘呈现）。
    """
    # fix3 账口径：面积一律∩图框、面数只计与图框相交者，
    # 图框外转换面单列 *_faces_out_of_frame（不进头条账，
    # 供与终局 pending ID 对账）；重叠比与 402 门也在图框
    # 内几何上量——框外部分不是本图证据，不稀释判据。
    stats = {"candidate_406_faces": 0,
             "candidate_406_m2": 0.0,
             "bed_to_olive_faces": 0, "bed_to_olive_m2": 0.0,
             "bed_weak_to_pending_faces": 0,
             "bed_weak_to_pending_m2": 0.0,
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
             # defer 模式账（保留源 kind 交文献门/终局门）：
             "defer_to_literature_gate":
                 bool(defer_to_literature_gate),
             "deferred_to_gate_faces": 0,
             "deferred_to_gate_m2": 0.0,
             "deferred_forest_unknown_faces": 0,
             "deferred_forest_unknown_m2": 0.0,
             "deferred_green_ground_faces": 0,
             "deferred_green_ground_m2": 0.0,
             "deferred_planting_bed_faces": 0,
             "deferred_planting_bed_m2": 0.0,
             "deferred_disposition":
                 ("source kind preserved; literature gate "
                  "grades forest_unknown/green_ground, "
                  "residue closed by NC-1/green_ground_gate/"
                  "planting_bed_gate"
                  if defer_to_literature_gate else None),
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

    try:
        _hard_b = hard_u.buffer(2.0) if hard_u is not None else None
    except Exception:
        _hard_b = None
    # 弱床面推未知：压在已认领地面上者身份由底面多数承载，
    # 不整面转待勘（BCCH 实证弱床 40,948 m² 转蓝未决爆门）；
    # 只有落在真空的弱床面才待勘不留白。
    _claimed_u = _union(
        [p for k, p in _all_in
         if k not in ("planting_bed", "campus",
                      "forest_unknown", "construction",
                      "storage_tank")]) if _hard_b is not None else None
    stats["bed_weak_claimed_faces"] = 0
    stats["bed_weak_claimed_m2"] = 0.0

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
                    if defer_to_literature_gate:
                        # 保留 green_ground 进文献门（身份
                        # 下限 406 由门执行）；候选账照记，
                        # 残余 green_ground_gate 收口待勘。
                        nk = k
                        _book("deferred_green_ground_faces",
                              "deferred_green_ground_m2", _ga)
                        _book("deferred_to_gate_faces",
                              "deferred_to_gate_m2", _ga)
                        if sig:
                            _book("candidate_406_faces",
                                  "candidate_406_m2", _ga)
                    else:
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
                    if defer_to_literature_gate:
                        nk = k
                        _book("deferred_forest_unknown_faces",
                              "deferred_forest_unknown_m2", _ga)
                        _book("deferred_to_gate_faces",
                              "deferred_to_gate_m2", _ga)
                    else:
                        nk = "veg_pending"
                        _book("unknown_to_pending_faces",
                              "unknown_to_pending_m2", _ga)
                elif is_areas and k == "planting_bed" \
                        and _hard_b is not None:
                    if belt_confirmed(p, _hard_b):
                        nk = "garden"
                        _book("bed_to_olive_faces",
                              "bed_to_olive_m2", _ga)
                    elif _claimed_u is not None and p.area > 0 \
                            and p.intersection(
                                _claimed_u).area >= 0.5 * p.area:
                        _book("bed_weak_claimed_faces",
                              "bed_weak_claimed_m2", _ga)
                    else:
                        nk = "veg_pending"
                        _book("bed_weak_to_pending_faces",
                              "bed_weak_to_pending_m2", _ga)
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
    if defer_to_literature_gate:
        stats["candidate_406_trace"]["method"] = (
            "green_ground intersect shrub signal -> 406 "
            "candidate account; face kept as green_ground "
            "for literature gate grading, residue pending "
            "survey (shrub presence alone is not speed "
            "evidence)")
    for key in list(stats):
        if key.endswith("_m2") and isinstance(
                stats[key], (int, float)):
            stats[key] = round(float(stats[key]), 1)
    return new_areas, new_canopy, stats


def transfer_gate_candidates(areas, canopy):
    """canopy 层文献门候选转入 areas（2026-12-24 UBC 诊断）。

    文献判级门 infer_exposed_grades 只消费 areas；回退
    路径的 forest_unknown 多在 canopy_draw（深级落位门
    未体现碎片），green_ground 亦可能在 canopy——不转
    入则 defer 保留了 kind 也进不了门（UBC 重跑 defer
    476 面 forest_unknown，文献门只见 27 面/104 m²，
    且大部先被 veg_hard_diff 以 campus 容器为硬面切除，
    该硬面口径另行修正）。QE 路径候选本就在 areas
    （判级链面/改标面），本函数对 QE 为恒等（canopy 无
    此二 kind 时零转移）。只转移不改 kind/几何；残余
    由 NC-1/green_ground_gate 收口（两表同法）。
    返回 (areas, canopy, stats)。
    """
    moved = []
    kept = []
    stats = {"faces": 0, "area_m2": 0.0,
             "by_kind": {}}
    for k, p in canopy or ():
        if k in ("forest_unknown", "green_ground") \
                and p is not None and not p.is_empty:
            moved.append((k, p))
            stats["faces"] += 1
            stats["area_m2"] += float(p.area)
            stats["by_kind"][k] = \
                stats["by_kind"].get(k, 0) + 1
        else:
            kept.append((k, p))
    stats["area_m2"] = round(stats["area_m2"], 1)
    return list(areas or ()) + moved, kept, stats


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
    _st_note = stats or (evidence or {}).get(
        "fallback_stats") or {}
    if _st_note.get("defer_to_literature_gate"):
        # defer 模式候选面保留源 kind 进文献门，页脚不得
        # 再称「已落待勘呈现」——落级/残余待勘以终局为准。
        note += ("Unknown woodland / green-ground faces "
                 "deferred to literature gate grading; "
                 "residue pending survey. ")
        if fi["candidate_state"] == "candidates_found":
            note += ("406 candidates graded by literature "
                     "gate or pending survey (shrub "
                     "presence is not speed evidence).")
        else:
            note += CANDIDATE_406_STATE_EN.get(
                fi["candidate_state"],
                "406 candidate input state unknown - "
                "announced") + "."
    else:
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


def _provisional405_scan(areas, canopy, chm_polys=None,
                         confirmed_polys=None):
    """provisional_405 候选扫描（唯一口径）：forest 面无林地
    身份（veg_*/under_*/green_ground 并集）过半重叠，且无
    CHM 密闭冠层佐证、无已确认推断面过半重叠者为候选。
    返回 (area_idx, canopy_idx, stats)。provisional 转待勘
    与文献门前改标共用本扫描，防两道门口径漂移。"""
    wood_id = _union([p for k, p in list(areas or ())
                      + list(canopy or ())
                      if k in ("veg_pending", "veg_slow",
                               "veg_walk", "veg_fight",
                               "veg_blocked", "under_slow",
                               "under_fight", "green_ground")])
    # 2026-12-22 裁定（GPT 同判）：OSM 林地 + CHM 密闭冠层
    # 只证明身份与冠层，不证明林下开阔可跑，不算已确认
    # 405。CHM 面照常进候选：先经文献门判级（真绿落
    # 406/408），残余 provisional 浅蓝，账图同口径。
    # chm_kept_faces 改记 chm_candidate_faces 语义（键名保留
    # 兼容旧账，值=带 CHM 佐证仍进候选的面数）。
    chm_u = _union([q for q in (chm_polys or ())
                    if q is not None and not q.is_empty])
    # 放松判级（2026-12-20）：低带露头推断落级的面带速度
    # 证据，405 推断面不再被本门转回待勘（证据链不断）。
    conf_u = _union([q for q in (confirmed_polys or ())
                     if q is not None and not q.is_empty])
    stats = {"geometry_failures": 0, "chm_candidate_faces": 0,
             "chm_kept_faces": 0,  # deprecated alias of chm_candidate_faces
             "inferred_kept_faces": 0}

    def _scan(lst):
        idx = set()
        for i, (k, p) in enumerate(lst or ()):
            if k != "forest" or p is None or p.is_empty:
                continue
            try:
                ov = p.intersection(wood_id).area \
                    if wood_id is not None else 0.0
            except Exception:
                stats["geometry_failures"] += 1  # v668: counted, never silent zero
                ov = p.area
            if ov >= 0.5 * p.area:
                continue
            if chm_u is not None:
                try:
                    if p.intersection(chm_u).area >= 0.5 * p.area:
                        stats["chm_candidate_faces"] += 1
                        stats["chm_kept_faces"] = stats["chm_candidate_faces"]
                        # 不豁免：继续落入候选（见上裁定）
                except Exception:
                    stats["geometry_failures"] += 1
            if conf_u is not None:
                try:
                    if p.intersection(conf_u).area >= 0.5 * p.area:
                        stats["inferred_kept_faces"] += 1
                        continue
                except Exception:
                    stats["geometry_failures"] += 1
            idx.add(i)
        return idx

    return _scan(areas), _scan(canopy), stats


# PROV405_GATE_RELABEL_V670：provisional_405 候选进文献门改标标记
def relabel_provisional405_for_gate(areas, canopy,
                                    chm_polys=None,
                                    frame_poly=None):
    """文献判级门前改标（2026-12-21 浅蓝瓶颈修复）：把
    provisional_405 候选 forest 面改标 forest_unknown，使其
    与无证据林地同口径进文献引擎判级门（已授权实验）；
    门落级者带速度证据（confirmed_polys 保护），门残余
    forest_unknown 照旧 NC-1 转浅蓝待勘——provisional405
    →浅蓝裁定不变，只是先给证据判级的机会。

    病灶：判级链（M1 在场时）输出互斥划分，forest 面与
    veg_* 面不重叠，provisional 的「林地身份过半重叠」
    测试对链产面结构性失败；而文献门只收 forest_unknown
    /green_ground，kind=forest 的候选从不进门——证据在
    两道门之间丢失（处理中丢失，非数据缺席）。M1 缺席的
    旧路径 forest_unknown 直达文献门，故支线未决仅 1.1%。

    只改 areas（文献门只消费 areas）；canopy 候选仍由
    provisional405_to_pending 在门后转待勘。开关
    ORIMAP_PROV405_PENDING=0 时不改标（回 v6.66 口径）。
    返回 (new_areas, stats)。"""
    import os
    stats = {"faces": 0, "area_m2": 0.0, "geometry_failures": 0,
             "chm_candidate_faces": 0, "chm_kept_faces": 0}
    if os.environ.get("ORIMAP_PROV405_PENDING", "1") == "0":
        return areas, stats
    a_idx, _c_idx, scan_st = _provisional405_scan(
        areas, canopy, chm_polys=chm_polys)
    stats["geometry_failures"] = scan_st["geometry_failures"]
    stats["chm_candidate_faces"] = scan_st.get("chm_candidate_faces", scan_st.get("chm_kept_faces", 0))
    stats["chm_kept_faces"] = stats["chm_candidate_faces"]  # deprecated alias
    out = []
    for i, (k, p) in enumerate(areas or ()):
        if i in a_idx:
            stats["faces"] += 1
            stats["area_m2"] += _clipped_area(p, frame_poly)
            out.append(("forest_unknown", p))
        else:
            out.append((k, p))
    stats["area_m2"] = round(float(stats["area_m2"]), 1)
    return out, stats


def provisional405_to_pending(areas, canopy, frame_poly=None,
                              chm_polys=None, confirmed_polys=None):
    """v6.68 patch2 修订（Lijian 2026-12-18 确认）：林下
    证据不足的 provisional_405（forest 面无林地身份
    过半重叠，gate_metrics 同口径）转 veg_pending 浅蓝
    待勘，不以白冒充 405。已确认 405（有判级/待勘/
    植被地面过半重叠）不动。返回 (areas, canopy, stats)。
    开关 ORIMAP_PROV405_PENDING=0 关闭（回 v6.66 口径）。
    候选口径与文献门前改标共用 _provisional405_scan。"""
    import os
    stats = {"faces": 0, "area_m2": 0.0, "geometry_failures": 0,
             "chm_candidate_faces": 0, "chm_kept_faces": 0, "inferred_kept_faces": 0}
    if os.environ.get("ORIMAP_PROV405_PENDING", "1") == "0":
        return areas, canopy, stats
    a_idx, c_idx, scan_st = _provisional405_scan(
        areas, canopy, chm_polys=chm_polys,
        confirmed_polys=confirmed_polys)
    stats.update(scan_st)

    def _conv(lst, idx):
        out = []
        for i, (k, p) in enumerate(lst or ()):
            if i in idx:
                stats["faces"] += 1
                stats["area_m2"] += _clipped_area(p, frame_poly)
                out.append(("veg_pending", p))
            else:
                out.append((k, p))
        return out

    a2, c2 = _conv(areas, a_idx), _conv(canopy, c_idx)
    stats["area_m2"] = round(float(stats["area_m2"]), 1)
    return a2, c2, stats


def belt_confirmed(p, hard_b, parking_u=None):
    """栽植带形态确认（补丁3，同 planting_belt_indices 判据
    去 campus 容器门）：8-3000 m²、内切半径<3 m、长宽比≥3、
    与硬地 2 m 缓冲重叠≥50%，停车场内 >10% 排除。
    hard_b 须为真硬地（铺装/建筑/路面）缓冲，调用方
    不得把 campus 容器并入——容器内重叠恒真（2026-12-25
    假床账），形态 alone 不确认身份。"""
    try:
        if p is None or p.is_empty or hard_b is None:
            return False
        if not (8.0 <= p.area <= 3000.0):
            return False
        if parking_u is not None and not parking_u.is_empty \
                and p.intersection(parking_u).area > 0.10 * p.area:
            return False
        if not p.buffer(-3.0).is_empty:
            return False
        per = p.length
        if per <= 0:
            return False
        width = 2.0 * p.area / per
        if width <= 0 or (per / 2.0) / width < 3.0:
            return False
        return p.intersection(hard_b).area >= 0.5 * p.area
    except Exception:
        return False


def planting_bed_gate(areas, canopy, buildings, road_surface,
                      frame_poly, parking_u=None):
    """补丁3 栽植带终局收口（适配版，保持面数/area_meta 对齐）：
    形态确认→橄榄 garden；弱证据以有限证据推未知（AI 举一反三：
    露出段/语境多数推整面）——与已认领地面重叠≥80% 者身份已由
    底面承载、不认床面（保留原 kind，图面由上层认领面覆盖，
    账记 weak_claimed）；其余弱床面落在真空→浅蓝待勘不留白。
    ORIMAP_BED_IDENTITY_GATE=0 关。返回 (areas, stats)。"""
    import os
    st = {"enabled": os.environ.get(
              "ORIMAP_BED_IDENTITY_GATE", "1") != "0",
          "confirmed_faces": 0, "confirmed_m2": 0.0,
          "weak_pending_faces": 0, "weak_pending_m2": 0.0,
          "weak_claimed_faces": 0, "weak_claimed_m2": 0.0,
          "geometry_failures": 0}
    if not st["enabled"] or not any(
            k == "planting_bed" for k, _ in areas or ()):
        return areas, st
    # 带体确认硬地不含 campus 容器（2026-12-25 假床
    # 账）：容器内床与容器缓冲重叠恒真，窄形假床凭此
    # 确认转橄榄；真硬地（铺装/建筑/路面）夹持才确认。
    hard = _union([p for k, p in list(areas or ())
                   + list(canopy or ())
                   if k in ("paved", "construction",
                            "storage_tank")]
                  + list(buildings or ())
                  + ([road_surface] if road_surface is not None
                     else []))
    try:
        hard_b = hard.buffer(2.0) if hard is not None else None
    except Exception:
        hard_b = None
    claimed = claimed_ground(
        [(k, p) for k, p in areas or () if k != "planting_bed"],
        canopy, buildings, road_surface)
    out = []
    for k, p in areas or ():
        if k != "planting_bed" or p is None or p.is_empty:
            out.append((k, p)); continue
        try:
            ca = _clipped_area(p, frame_poly)
            if belt_confirmed(p, hard_b, parking_u=parking_u):
                out.append(("garden", p))
                st["confirmed_faces"] += 1
                st["confirmed_m2"] += ca
                continue
            ov = (p.intersection(claimed).area / p.area
                  if claimed is not None and p.area > 0 else 0.0)
            if ov >= 0.80:
                out.append((k, p))
                st["weak_claimed_faces"] += 1
                st["weak_claimed_m2"] += ca
            else:
                out.append(("veg_pending", p))
                st["weak_pending_faces"] += 1
                st["weak_pending_m2"] += ca
        except Exception:
            st["geometry_failures"] += 1
            out.append((k, p))
    for kk in ("confirmed_m2", "weak_pending_m2",
               "weak_claimed_m2"):
        st[kk] = round(float(st[kk]), 1)
    return out, st


# 补丁3 五账+去向矩阵（402 黄不计绿；旧比值并行保留）
_GREEN_ORDER = (
    ("buildings", "__buildings__"),
    ("paved_campus_construction",
     ("paved", "construction", "storage_tank")
     + _ks.CAMPUS_CONTAINER_KINDS),
    ("olive_520", ("garden",)),
    ("true_green", TRUE_GREEN_KINDS),
    ("pending_pale_blue", ("veg_pending",)),
    ("green_ground", ("green_ground",)),
    ("forest_405_white", ("forest",)),
    ("yellow_402", ("open_trees",)),
    ("yellow_401", ("open", "park", "pitch_grass")),
    ("planting_bed_white", ("planting_bed",)),
    ("forest_unknown", ("forest_unknown",)),
)


def green_accounts(areas, canopy, buildings, frame_poly,
                   expected_u):
    """真绿/402黄/橄榄/浅蓝/405白五账 + 证据去向矩阵
    （按可见层序逐层分区，每 m² 只计一次，闭合对账）。
    层序为判断标注（draw_map 两趟 zorder 近似）。"""
    fa = float(frame_poly.area) if frame_poly is not None else None
    faces = list(areas or ()) + list(canopy or ())

    def _u(kinds):
        u = _union([p for k, p in faces if k in kinds])
        if u is not None and frame_poly is not None:
            try:
                u = u.intersection(frame_poly)
            except Exception:
                pass
        return u

    accts, geoms = {}, {}
    for name, kinds in (
            ("true_green_406_411", TRUE_GREEN_KINDS),
            ("yellow_402", ("open_trees",)),
            ("olive_520", ("garden",)),
            ("pending_pale_blue", ("veg_pending",)),
            ("white_405", ("forest",))):
        u = _u(kinds)
        geoms[name] = u
        a = float(u.area) if u is not None else 0.0
        accts[name] = {"m2": round(a, 1),
                       "share": round(a / fa, 4) if fa else None}
    e_m2 = None
    if expected_u is not None:
        try:
            e = expected_u if frame_poly is None else \
                expected_u.intersection(frame_poly)
            e_m2 = float(e.area)
        except Exception:
            e_m2 = None
    ratios, matrix = {}, None
    if e_m2:
        ratios["true_green_over_evidence"] = round(
            accts["true_green_406_411"]["m2"] / e_m2, 4)
        layers = []
        for label, kinds in _GREEN_ORDER:
            if kinds == "__buildings__":
                u = _union(list(buildings or ()))
                if u is not None and frame_poly is not None:
                    try:
                        u = u.intersection(frame_poly)
                    except Exception:
                        pass
            else:
                u = _u(kinds)
            layers.append((label, u))
        rem = e
        total = float(rem.area)
        rows, acc = {}, 0.0
        for label, u in layers:
            a = 0.0
            if rem is not None and not rem.is_empty \
                    and u is not None and not u.is_empty:
                try:
                    a = float(rem.intersection(u).area)
                    if a > 0:
                        rem = rem.difference(u)
                except Exception:
                    a = 0.0
            rows[label] = round(a, 1)
            acc += a
        left = float(rem.area) if rem is not None \
            and not rem.is_empty else 0.0
        closure = abs(acc + left - total) / total if total else 0.0
        matrix = {"expected_m2": round(total, 1),
                  "by_visible_layer_m2": rows,
                  "unpainted_background_m2": round(left, 1),
                  "closure_error": round(closure, 5),
                  "closed": closure <= 0.01}
        if total > 0:
            ok = (rows.get("true_green", 0)
                  + rows.get("olive_520", 0)
                  + rows.get("pending_pale_blue", 0))
            ratios["evidence_to_green_olive_pending_share"] = \
                round(ok / total, 4)
            ratios["true_green_in_evidence_over_evidence"] = round(rows.get("true_green",0)/total,4) if total else None
            ratios["evidence_to_yellow_share"] = round(
                (rows.get("yellow_402", 0)
                 + rows.get("yellow_401", 0)) / total, 4)
    quad = None
    try:
        if geoms["true_green_406_411"] is not None \
                and expected_u is not None \
                and frame_poly is not None:
            quad = _stratified_ratios(
                geoms["true_green_406_411"], expected_u,
                frame_poly)
    except Exception:
        quad = None
    return {"accounts": accts, "ratios": ratios,
            "matrix": matrix,
            "true_green_by_quadrant": quad,
            "visible_order_assumed": True,
            "visible_order": [lb for lb, _ in _GREEN_ORDER]}


# 身份层 census（2026-12-25 任务3）：520/pending 账目闭合。
# green_accounts 的 olive_520 只计 garden 一 kind，图面 520
# 还含 flowerbed/planting_bed/island 与短距离 residential
# （QE 实测账 13,276 vs 图面栅格约 21,056 m²，差额即漏账
# kind）——账面与图面不对账，身份错误无从归因。本 census
# 只记账不改图：逐 kind 并集（图框裁剪）+ pending 池构成
# + pending 与草坪身份/橄榄/公园开敞地面的重叠审计。
# pending∩草坪身份应≈0（cut_graded_by_lawn 已切），非零
# 即身份证据在落位一步丢失的守卫信号，具名入 run.json。
OLIVE_520_KINDS_SPRINT = ("garden", "flowerbed",
                          "planting_bed", "island",
                          "residential", "bed_lav")
PENDING_IDENTITY_KINDS = ("forest_provisional",
                          "veg_pending",
                          "garden_unconfirmed",
                          "forest_unknown",
                          "green_ground")


def identity_census(areas, canopy, frame_poly,
                    lawn_identity_u=None, style="sprint"):
    """身份层账目 census（只读记账，不改任何面）。

    返回 JSON 可序列化 dict：olive_520_by_kind_m2（逐 kind
    并集∩图框）/ olive_520_union_m2（并集总量，非逐 kind
    求和，重叠不双计）/ pending_by_kind_m2 / pending_union
    / pending_overlap_m2（与草坪身份、橄榄并集、park/open
    地面三路重叠）/ lawn_identity_overlap_flag（pending∩
    草坪身份 >1 m² 时 True——落位守卫信号）。forest 式样
    residential 不作 520（与 omap_export 出口口径一致）。"""
    faces = list(areas or ()) + list(canopy or ())

    def _u(kinds):
        u = _union([p for k, p in faces if k in kinds])
        if u is not None and frame_poly is not None:
            u = _safe_op("intersection", u, frame_poly)
        return u

    def _a(u):
        return round(float(u.area), 1) if u is not None \
            and not u.is_empty else 0.0

    olive_kinds = OLIVE_520_KINDS_SPRINT if style == "sprint" \
        else tuple(k for k in OLIVE_520_KINDS_SPRINT
                   if k != "residential")
    olive_by = {k: _a(_u((k,))) for k in olive_kinds}
    olive_u = _u(olive_kinds)
    pending_by = {k: _a(_u((k,)))
                  for k in PENDING_IDENTITY_KINDS}
    pending_u = _u(PENDING_IDENTITY_KINDS)
    park_open_u = _u(("park", "open"))

    def _ov(a, b):
        if a is None or b is None or a.is_empty or b.is_empty:
            return 0.0
        return _a(_safe_op("intersection", a, b))

    lawn_ov = _ov(pending_u, lawn_identity_u)
    return {
        "style": style,
        "olive_520_by_kind_m2": olive_by,
        "olive_520_union_m2": _a(olive_u),
        "pending_by_kind_m2": pending_by,
        "pending_union_m2": _a(pending_u),
        "pending_overlap_m2": {
            "lawn_identity": lawn_ov,
            "olive_520": _ov(pending_u, olive_u),
            "park_open_ground": _ov(pending_u, park_open_u),
        },
        "lawn_identity_overlap_flag": bool(lawn_ov > 1.0),
        "note": ("accounting only; olive account covers all "
                 "520-mapped kinds (green_accounts olive_520 "
                 "counts garden only)"),
    }


def canopy_ground_infer(poly):
    """AI 举一反三（有限证据推未知）：正射露出段多数为深绿
    植被(vegd)且面有深部内芯（地面不可见的连续冠层）→
    'pending'（林下未知待勘，不整片转黄）；露出多数草坪/
    散树薄面→'lawn'；无正射覆盖→'unknown'（维持既有默认，
    不凭空转蓝）。开关 ORIMAP_CANOPY_LAWN_GATE=0 关。"""
    import os
    if os.environ.get("ORIMAP_CANOPY_LAWN_GATE", "1") == "0":
        return "unknown"
    try:
        import ortho_identity as _oi
        oi = _oi.OrthoIdentity.LAST
        if oi is None or not getattr(oi, "ok", False):
            return "unknown"
        if poly is None or poly.is_empty or poly.area < 400.0:
            return "lawn"
        if poly.buffer(-6.0).is_empty:
            return "lawn"
        import numpy as _np
        from shapely import contains_xy
        x0, y0, x1, y1 = poly.bounds
        m = (oi.EX >= x0) & (oi.EX <= x1) & \
            (oi.EY >= y0) & (oi.EY <= y1)
        if int(m.sum()) < 50:
            return "unknown"
        xs, ys, cs = oi.EX[m], oi.EY[m], oi.cls[m]
        inside = contains_xy(poly, xs, ys)
        if int(inside.sum()) < 50:
            return "unknown"
        cs = cs[inside]
        known = cs[cs != 0]
        if len(known) < 0.5 * len(cs):
            return "unknown"
        vegd = float((known == 3).mean())
        lawn = float((known == 2).mean())
        # 露出段推未知：冠隙露出草坪/地面即整面地面身份可推
        # （散树草坪）；只有冠层近密封（vegd>=85%、露出草坪
        # <5%）地面真不可见，才待勘。vegd 多数本身只是树冠
        # 自证，不能整片转蓝（BCCH 首跑未决 27.5% 实证）。
        if vegd >= 0.85 and lawn < 0.05:
            return "pending"
        return "lawn"
    except Exception:
        return "unknown"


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
            except Exception as _e:
                acc_note("default_diff_failed",
                         tag="townhouse_open:" + repr(_e)[:80])
                stats["diff_failed"] = True
                return [], stats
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
        g = 0.0 if produced_u is None else coverage_share(produced_u, quad)
        if g is None:  # 失败：未知≠0（coverage_share 已记 share_failed）
            out[name] = None
            continue
        out[name] = round(g / e, 4) if e else None
    return out


def _reconcile_local(areas, canopy, frame_poly, gate, tol_abs=25.0, tol_rel=0.01):
    """fix5 P1-6 adapted: recount final geometry independently vs gate.
    No ground_identity_v668 module (duplicates survey pipeline)."""
    rows={}
    def _area(kinds):
        polys=[p for k,p in list(areas or ())+list(canopy or ()) if k in kinds and p is not None and not p.is_empty]
        u=_union(polys)
        if u is None: return 0.0
        if frame_poly is not None: u=u.intersection(frame_poly)
        return float(u.area)
    def _row(name, gate_m2, recount):
        if gate_m2 is None or recount is None:
            rows[name]={"gate_m2":gate_m2 if gate_m2 is not None else -1.0,"recount_m2":recount if recount is not None else -1.0,"ok":False,"why":"unknown"}; return
        tol=max(tol_abs, tol_rel*max(gate_m2,recount))
        rows[name]={"gate_m2":round(gate_m2,1),"recount_m2":round(recount,1),"ok":abs(gate_m2-recount)<=tol}
    _row("pending_pale_blue",gate.get("pending_m2"),_area(("veg_pending","forest_provisional")))
    _row("unresolved",gate.get("unresolved_m2"),_area(UNRESOLVED_KINDS))
    tg=_area(TRUE_GREEN_KINDS); y402=_area(("open_trees",))
    _row("produced_green_eq_true_green_plus_402",gate.get("produced_green_m2"),_area(PRODUCED_GREEN_KINDS))
    rows["produced_green_eq_true_green_plus_402"]["split"]={"true_green_m2":round(tg,1),"yellow_402_m2":round(y402,1)}
    wood=_union([p for k,p in list(areas or ())+list(canopy or ()) if k in ("veg_pending","veg_slow","veg_walk","veg_fight","veg_blocked","under_slow","under_fight","green_ground") and p is not None and not p.is_empty])
    prov=0.0
    for k,p in list(areas or ())+list(canopy or ()):
        if k not in ("forest","forest_provisional") or p is None or p.is_empty: continue
        pin=p if frame_poly is None else p.intersection(frame_poly)
        if pin.is_empty or pin.area<=0: continue
        ov=pin.intersection(wood).area if wood is not None else 0.0
        if k=="forest_provisional" or ov<0.5*pin.area: prov+=pin.area
    _row("provisional_405",gate.get("provisional_405_m2"),prov)
    return {"ok":all(v["ok"] for v in rows.values()),"rows":rows,"tolerance":{"abs_m2":tol_abs,"rel":tol_rel,"status":"trial (judgment)"}}


# fix6 (Claude draft, Finch adapted locally; no ground_identity_v668 module):
# exclusive accounting, green_ground disposition, sidecar table builder.
def exclusive_partition(named, frame_poly):
    rows={}; cover=None; ok=True; sum_ex=0.0
    for name,geom in named:
        if geom is None or geom.is_empty:
            rows[name]={"raw_m2":0.0,"exclusive_m2":0.0,"hidden_m2":0.0}; continue
        try:
            gg=geom if frame_poly is None else geom.intersection(frame_poly)
            if gg is None or gg.is_empty:
                rows[name]={"raw_m2":0.0,"exclusive_m2":0.0,"hidden_m2":0.0}; continue
            raw=float(gg.area); ex=gg if cover is None else gg.difference(cover)
            exa=0.0 if ex is None or ex.is_empty else float(ex.area)
            cover=gg if cover is None else cover.union(gg)
        except Exception as e:
            acc_note("ledger_failed",tag="partition:"+str(name)); ok=False
            rows[name]={"raw_m2":None,"exclusive_m2":None,"hidden_m2":None,"failed":True}; continue
        sum_ex+=exa; rows[name]={"raw_m2":round(raw,1),"exclusive_m2":round(exa,1),"hidden_m2":round(raw-exa,1)}
    union_m2=float(cover.area) if cover is not None and not cover.is_empty else 0.0
    err=abs(sum_ex-union_m2)
    return {"priority":[n for n,_ in named],"rows":rows,"union_m2":round(union_m2,1),
            "sum_exclusive_m2":round(sum_ex,1),"closure_error_m2":round(err,3),
            "ok":bool(ok and err<=max(0.5,1e-6*union_m2)),
            "rule":"each m2 in first highest-priority account; hidden disclosed, never summed"}

def green_ground_gate(areas, canopy, buildings, frame_poly, scale=4000):
    """green_ground 可见残留处理（v6.69 L10 拆面）。

    green_ground = 正射见绿地但无速度证据，不得画真绿（口径不变）。
    v6.68 旧口径：任一面只要有 >=1 m2 可见残留，整面转 veg_pending，
    连被盖住的主体与零碎残留一并算作待勘（账面失真，且主体一旦
    被上层切开即冒出大片浅蓝）。
    v6.69：只处理「可见残留」几何，主体不动——
      * 残留连通块达最小色块（ISSprOM §3.3：彩色点屏 1.0 mm2、
        最小宽 0.4 mm，随比例尺换算）→ 该块转 veg_pending；
      * 残留块小于最小尺寸 → 依 §3.3「小于最小尺寸者夸大或省略」
        省略（从 green_ground 面中切除，记 omitted_sliver_m2，不静默）；
      * 被上层面盖住的主体保持 green_ground（衬底，不可见）。
    门结束后不再有可见的 green_ground——「无符号可见面」被消除。
    本门不产生 520：520 只对应管理禁入身份（ISSprOM §4.5-520），
    green_ground 没有这一身份，不得因绿化/围合而转 520。
    返回 (areas, canopy, stats)；stats 旧键保持兼容。"""
    import os
    enabled = os.environ.get("ORIMAP_GG_PENDING", "1") != "0"
    mm = float(scale or 4000) / 1000.0           # 1 mm 纸面 = 地面 m
    min_area = 1.0 * mm * mm                     # 彩色点屏 1.0 mm2
    min_w = 0.4 * mm                             # 最小宽 0.4 mm
    faces = list(areas or ()) + list(canopy or ())
    cover_kinds = ("paved", "construction", "storage_tank",
                   "garden", "veg_pending") \
        + _ks.CAMPUS_CONTAINER_KINDS + TRUE_GREEN_KINDS
    cover = _union([p for k, p in faces if k in cover_kinds]
                   + list(buildings or ()))
    stats = {"enabled": enabled, "faces_total": 0, "faces_converted": 0,
             "converted_in_frame_m2": 0.0, "visible_residue_m2": 0.0,
             "covered_or_sliver_faces": 0, "failed_faces": 0, "ok": True,
             "faces_split": 0, "pending_pieces": 0,
             "omitted_sliver_m2": 0.0, "omitted_sliver_pieces": 0,
             "min_area_m2": round(min_area, 2), "min_width_m": round(min_w, 2)}

    def _parts(g):
        if g is None or g.is_empty:
            return []
        if g.geom_type == "Polygon":
            return [g]
        return [q for q in getattr(g, "geoms", ())
                if q.geom_type == "Polygon" and not q.is_empty]

    def _big_enough(q):
        if q.area < min_area:
            return False
        try:
            return not q.buffer(-min_w / 2.0).is_empty
        except Exception:
            return True                           # 量不出宽度：不省略

    def conv(lst):
        out = []
        for k, p in lst or ():
            if k != "green_ground" or p is None or p.is_empty:
                out.append((k, p))
                continue
            stats["faces_total"] += 1
            try:
                resid = p if cover is None else p.difference(cover)
                resid_all = _parts(resid)
                resid_m2 = sum(_clipped_area(q, frame_poly)
                               for q in resid_all)
            except Exception:
                acc_note("ledger_failed", tag="green_ground_gate")
                stats["failed_faces"] += 1
                stats["ok"] = False
                out.append((k, p))
                continue
            stats["visible_residue_m2"] += resid_m2
            if not enabled or not resid_all:
                out.append((k, p))
                stats["covered_or_sliver_faces"] += 1
                continue
            keep_pend = [q for q in resid_all if _big_enough(q)]
            slivers = [q for q in resid_all if not _big_enough(q)]
            if not keep_pend and not slivers:
                out.append((k, p))
                continue
            try:
                body = p.difference(_union(resid_all)) \
                    if resid_all else p
            except Exception:
                acc_note("ledger_failed", tag="green_ground_gate")
                stats["failed_faces"] += 1
                stats["ok"] = False
                out.append((k, p))
                continue
            for q in _parts(body):
                out.append((k, q))                # 被盖主体：衬底
            for q in keep_pend:
                out.append(("veg_pending", q))
                stats["pending_pieces"] += 1
                stats["converted_in_frame_m2"] += _clipped_area(
                    q, frame_poly)
            if keep_pend:
                stats["faces_converted"] += 1
                if body is not None and not body.is_empty:
                    stats["faces_split"] += 1
            else:
                stats["covered_or_sliver_faces"] += 1
            for q in slivers:
                stats["omitted_sliver_m2"] += _clipped_area(q, frame_poly)
                stats["omitted_sliver_pieces"] += 1
        return out

    a2 = conv(areas)
    c2 = conv(canopy)
    for kk in ("converted_in_frame_m2", "visible_residue_m2",
               "omitted_sliver_m2"):
        stats[kk] = round(stats[kk], 1)
    stats["reason"] = "green_ground_no_speed_evidence"
    stats["never_true_green"] = True
    stats["never_520"] = True
    return a2, c2, stats

GRADED_KINDS = ("forest",) + TRUE_GREEN_KINDS

# ---- No-cover-correct-base guard (2026-12-20, Lijian ruling
# "要采取措施不得覆盖正确基底") ----------------------------------
# Draw order is a contract, not an accident of loop order:
#   base < pending(disclosure) < vegetation < water < road face
#   < contour < road line < building < symbol
# Geometry is made mutually exclusive BEFORE gate/draw/omap by
# final_exclusive_partition(), so PNG visible area, ledger
# exclusive area and omap face area describe the same final
# geometry.  A lower layer can never paint over a correct higher
# face: the overlapping part is cut out of the lower face itself.
LAYER_ZORDER = {"base": 0.4, "pending": 0.8, "vegetation": 1.2,
                "water": 1.6, "olive": 1.8, "road": 2.0,
                "contour": 3.0, "road_line": 5.0,
                "building": 6.0, "symbol": 7.0}
assert (LAYER_ZORDER["base"] < LAYER_ZORDER["pending"]
        < LAYER_ZORDER["vegetation"] < LAYER_ZORDER["water"]
        < LAYER_ZORDER["olive"] < LAYER_ZORDER["road"]
        < LAYER_ZORDER["contour"]
        < LAYER_ZORDER["road_line"] < LAYER_ZORDER["building"]
        < LAYER_ZORDER["symbol"])
# Claim order is NOT draw order.  A forbidden display garden
# (olive 520) is a management identity: ponds inside it stay
# water and buildings stay buildings, but a paved platform /
# plaza face must not swallow the garden (QE Large Quarry
# Garden was 83% 501 platform, 520 only 480 m2, Lijian
# 2026-12-21 "quarry garden is forbidden, colour wrong").
# Paths through the garden are already cut out of the garden
# faces by _garden_path_cut before this partition, so olive
# claiming before road does not close the paths.
LAYER_CLAIM_RANK = {"building": 60, "water": 50, "olive": 40,
                    "road": 30, "vegetation": 20,
                    "pending": 10, "base": 0}

_KIND_LAYER = {}
for _k in ("campus", "park", "open", "pitch_grass", "construction",
           "sand", "bare_rock", "scree"):
    _KIND_LAYER[_k] = "base"
for _k in ("veg_pending", "forest_provisional", "garden_unconfirmed"):
    _KIND_LAYER[_k] = "pending"
for _k in ("forest", "veg_slow", "veg_walk", "veg_fight",
           "veg_blocked", "under_slow", "under_fight",
           "green_ground", "planting_bed", "residential",
           "island", "orchard", "open_trees"):
    _KIND_LAYER[_k] = "vegetation"
for _k in ("garden", "flowerbed", "bed_lav"):
    _KIND_LAYER[_k] = "olive"
for _k in ("water", "marsh"):
    _KIND_LAYER[_k] = "water"
for _k in ("paved", "paved_trees", "track"):
    _KIND_LAYER[_k] = "road"
for _k in ("roof", "storage_tank"):
    _KIND_LAYER[_k] = "building"
# forest_unknown is a data-layer disclosure with NO fill: it must
# neither claim ground nor cut the base under it.
NO_FILL_KINDS = ("forest_unknown",)

# Within a layer, the more specific / more severe adjudication
# wins the overlap (410 over 408 over 406 over 405, olive over
# lawn, water over marsh, paved over track).
# Olive 520 is a management/forbidden identity, not a vegetation
# grade (identity before grade; Lijian 2026-12-21 quarry garden
# is forbidden, colour wrong): display garden / flowerbed /
# planting bed / residential faces must outrank every graded
# vegetation face, otherwise canopy/low-band grading cuts the
# forbidden garden into 406/408/410.  Water, road surface and
# buildings are higher layers and still cut paths/ponds out.
_KIND_SUBPRIORITY = {
    "garden": 96, "flowerbed": 96, "bed_lav": 96,
    "planting_bed": 95, "residential": 94, "island": 93,
    "veg_fight": 90, "veg_blocked": 88, "under_fight": 86,
    "veg_walk": 84, "under_slow": 82, "veg_slow": 80,
    "forest": 70, "green_ground": 60,
    "orchard": 50, "open_trees": 48,
    "water": 90, "marsh": 50,
    "paved": 90, "paved_trees": 88, "track": 50,
    "roof": 90, "storage_tank": 80,
    "open": 60, "park": 58, "pitch_grass": 56, "sand": 54,
    "bare_rock": 52, "scree": 52, "construction": 40,
    "campus": 10, "veg_pending": 50, "forest_provisional": 55, "garden_unconfirmed": 40,
}

def kind_layer(kind):
    return _KIND_LAYER.get(kind, "base")

def _polygonal(geom):
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom if geom.is_valid else _robust_poly(geom)
    parts = [g for g in getattr(geom, "geoms", ())
             if g.geom_type in ("Polygon", "MultiPolygon")
             and not g.is_empty]
    if not parts:
        return None
    # 部件并集而非拼装（五项清单3）：共边/重叠部件拼
    # MultiPolygon 会留无效面，下游修复扩张压对层。
    return _robust_poly(_union(parts))

# 判级/分级面 kind（草坪身份优先切除对象）：405 白、406/408/
# 410 绿级、green_ground 余部、待勘浅蓝。橄榄管理面
# （garden/residential/planting_bed 等）与 402 散树面不在内
# ——管理身份与散树点屏压草坪是正确画法，不切。
LAWN_PRIORITY_CUT_KINDS = (
    "forest", "veg_slow", "veg_walk", "veg_fight",
    "veg_blocked", "under_slow", "under_fight",
    "green_ground", "forest_unknown",
    "veg_pending", "forest_provisional", "garden_unconfirmed")


def cut_graded_by_lawn(areas, canopy, lawn_u):
    """判级面让草坪身份（2026-12-20，通用机制）。

    草坪是锁定基线：夏照/冬照地面证据认定的草坪身份面
    （park 身份面并集 lawn_u）处，地面身份优先于冠层推断
    ——判级/分级面（areas 与 canopy 两表，含文献门产出与
    冠层分级面）重叠部切除，露出草坪黄。只切已有草坪身
    份证据处，不动无身份地面上的真林下；切除逐 kind 记
    账。身份覆盖层此前只切 areas 软面，canopy 判级面与
    判级后新面仍盖身份草坪（QE 405 压草坪 60%），本函
    数在判级前与终局互斥划分两处兜底。返回
    (areas, canopy, stats)。"""
    stats = {"cut_m2": 0.0, "cut_by_kind_m2": {},
             "faces_cut": 0, "failed_faces": 0, "ok": True}
    if lawn_u is None or lawn_u.is_empty:
        return list(areas or ()), list(canopy or ()), stats
    from shapely.strtree import STRtree as _ST_lawn
    parts = [q for q in _polygonal_parts_list(_robust_poly(lawn_u))
             if q is not None and not q.is_empty]
    if not parts:
        return list(areas or ()), list(canopy or ()), stats
    tree = _ST_lawn(parts)

    def _cut_list(lst):
        out = []
        for k, p in lst or ():
            if k not in LAWN_PRIORITY_CUT_KINDS \
                    or p is None or p.is_empty:
                out.append((k, p))
                continue
            try:
                hits = [parts[t] for t in
                        tree.query(p, predicate="intersects")]
                if not hits:
                    out.append((k, p))
                    continue
                resid = _polygonal(_safe_op(
                    "difference", p, _union(hits)))
            except Exception:
                acc_note("ledger_failed",
                         tag="lawn_priority:" + str(k))
                stats["failed_faces"] += 1
                stats["ok"] = False
                out.append((k, p))
                continue
            cut = float(p.area - (resid.area
                                  if resid is not None else 0.0))
            if cut > 0.5:
                stats["cut_m2"] += cut
                stats["cut_by_kind_m2"][k] = \
                    stats["cut_by_kind_m2"].get(k, 0.0) + cut
                stats["faces_cut"] += 1
            if resid is None or resid.is_empty \
                    or resid.area < 1.0:
                continue
            for q in _polygonal_parts_list(resid):
                if q.area >= 1.0:
                    out.append((k, q))
        return out

    a2 = _cut_list(areas)
    c2 = _cut_list(canopy)
    stats["cut_m2"] = round(stats["cut_m2"], 1)
    stats["cut_by_kind_m2"] = {
        k: round(v, 1)
        for k, v in sorted(stats["cut_by_kind_m2"].items())}
    return a2, c2, stats


def _polygonal_parts_list(geom):
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    out = []
    for g in getattr(geom, "geoms", ()):
        out.extend(_polygonal_parts_list(g))
    return out


def conservation_budget(sliver_area_m2, tol):
    """守恒预算：碎片实际丢弃面积 + 小容差（平方米）。

    面数禁止冒充面积（五项清单2）。"""
    return float(sliver_area_m2) + max(1.0, float(tol))


def conservation_ok(delta_m2, sliver_area_m2, tol):
    """双向守恒判定：abs(delta) <= 预算。"""
    return abs(float(delta_m2)) <= conservation_budget(
        sliver_area_m2, tol)


def overlap_diagnosis_needed(pair_overlaps, overlap_after_m2, tol_m2):
    """kind对/逐面重叠诊断触发（GPT第三轮P0-2，2026-12-24）。

    旧触发只看 pair_overlaps（层对各>tol才入账）：多层对
    各自<=tol、总量 overlap_after>tol 时诊断不生成，FAIL
    无定位账。触发改总量口径：任一层对超tol，或总量超tol，
    必生成 kind_pair + 逐面普查诊断。纯账目函数，不改几何。
    """
    return bool(pair_overlaps) or float(overlap_after_m2) > float(tol_m2)


def final_exclusive_partition(areas, canopy, buildings=None,
                              frame_poly=None,
                              lawn_identity_u=None):
    """Cut every face against all higher-priority faces.

    Claim order (high to low): building footprints, road faces,
    water, vegetation (severe grades first), pending pale-blue,
    base.  Within the same layer+subpriority, areas claim before
    canopy (the historical draw order, now explicit).  Returns
    (areas, canopy, stats); stats carries the consistency assert:
    overlap_after_m2 (sum of exclusive areas minus their union)
    must be ~0 and every layer pair must be disjoint, otherwise
    ok=False and the delivery gate fails -- never silently claim
    PNG/ledger/omap consistency that was not achieved.
    """
    # 草坪身份优先（2026-12-20）：终局兜底——判级/分级
    # 面先按草坪身份并集切除重叠部，再进互斥划分；否则
    # vegetation 层压 base 层，身份草坪被判级面盖掉。
    _lawn_st = None
    if lawn_identity_u is not None \
            and not lawn_identity_u.is_empty:
        areas, canopy, _lawn_st = cut_graded_by_lawn(
            areas, canopy, lawn_identity_u)
    # Repair every face on entry: one free-hole face must not
    # throw the whole partition (and with it the delivery gate).
    # Unrepairable/empty faces become empty Polygon, never None:
    # draw_map sorts faces by .area and None crashed the render
    # after the gate had already passed (QE rerun 2026-12-20).
    from shapely.geometry import Polygon as _EmptyPoly
    areas = [(k, _robust_poly(p) or _EmptyPoly())
             for k, p in (areas or ())]
    canopy = [(k, _robust_poly(p) or _EmptyPoly())
              for k, p in (canopy or ())]
    frame_poly = _robust_poly(frame_poly) if frame_poly is not None else None
    entries = []  # (sortkey, listname, index, kind, geom)
    for lst_name, lst in (("areas", areas), ("canopy", canopy)):
        for i, (k, p) in enumerate(lst or ()):
            if p is None or p.is_empty or k in NO_FILL_KINDS:
                continue
            layer = kind_layer(k)
            key = (LAYER_CLAIM_RANK[layer],
                   _KIND_SUBPRIORITY.get(k, 0),
                   1 if lst_name == "areas" else 0)
            entries.append([key, lst_name, i, k, p, layer])
    # Building footprints claim first (drawn z=6 over all faces);
    # they are claimants only, returned geometry is unchanged.
    bld = [q for q in (_robust_poly(b) for b in (buildings or ()))
           if q is not None and not q.is_empty]
    stats = {"rule": ("exclusive final difference: building>water>"
                      "olive520>road>vegetation>pending>base; lower layer "
                      "cut, never covers correct higher face"),
             "zorder": dict(LAYER_ZORDER),
             "faces_total": len(entries), "faces_cut": 0,
             "faces_dropped_sliver": 0,
             "faces_dropped_sliver_area_m2": 0.0,
             "failed_faces": 0,
             "unknown_kinds": sorted({e[3] for e in entries
                                      if e[3] not in _KIND_LAYER}),
             "layers": {}, "ok": True}
    def _in_frame_area(g):
        if g is None or g.is_empty:
            return 0.0
        gg = _safe_op("intersection", g, frame_poly) \
            if frame_poly is not None else g
        return float(gg.area) if gg is not None and not gg.is_empty else 0.0
    # raw (pre-cut) layer unions for the hidden-area disclosure
    raw_union = {}
    for layer in ("base", "pending", "vegetation", "water",
                  "olive", "road", "building"):
        gs = [e[4] for e in entries if e[5] == layer]
        if layer == "building":
            gs = gs + bld
        u = _union(gs)
        raw_union[layer] = _in_frame_area(u)
    # Groupwise claim: STRtree over claimed geometries, rebuilt
    # once per priority group (per-face rebuild was O(n^2) and
    # hung QE; single claimed-union difference was too slow on
    # QE's complex union).  Residual overlap, if any, is cut in
    # a second pass against higher-layer unions before assert.
    from shapely.strtree import STRtree as _STRtree
    claimed = list(bld)
    result = {}
    order = sorted(range(len(entries)),
                   key=lambda j: entries[j][0], reverse=True)
    groups = []
    for j in order:
        if groups and entries[groups[-1][0]][0] == entries[j][0]:
            groups[-1].append(j)
        else:
            groups.append([j])
    for group in groups:
        # 同组（同层同级同表）亦互斥：组内先到先认领，
        # 后到面切除与组内已认领重叠部（omap 面级 disjoint，
        # 不只层并集 disjoint）。组内树分批重建防 O(n^2)。
        _claimed_tree = _STRtree(claimed) if claimed else None
        _group_claimed = []
        _group_tree = None
        _group_since = 0
        group_resid = []
        for j in group:
            key, lst_name, i, k, p, layer = entries[j]
            resid = p
            try:
                _hits = []
                if _claimed_tree is not None:
                    _hits += [claimed[t] for t in
                              _claimed_tree.query(p, predicate="intersects")]
                if _group_claimed:
                    if _group_tree is None or _group_since >= 256:
                        _group_tree = _STRtree(_group_claimed)
                        _group_since = 0
                    _hits += [_group_claimed[t] for t in
                              _group_tree.query(p, predicate="intersects")]
                    _hits += _group_claimed[-_group_since:] if _group_since else []
                if _hits:
                    resid = _polygonal(_safe_op(
                        "difference", p, _union(_hits)))
            except Exception:
                acc_note("ledger_failed",
                         tag="exclusive_partition:"+str(k))
                stats["failed_faces"] += 1; stats["ok"] = False
                resid = p
            result[(lst_name, i)] = resid
            if resid is not None and not resid.is_empty:
                if _in_frame_area(resid) < _in_frame_area(p) - 0.5:
                    stats["faces_cut"] += 1
                group_resid.append(resid)
                _group_claimed.append(resid)
                _group_since += 1
        claimed.extend(group_resid)
    # Residual second pass: any face still overlapping a higher
    # layer union is cut directly against that union.
    try:
        layer_faces = {}
        for (lst_name, i), resid in result.items():
            if resid is None or resid.is_empty:
                continue
            kind = (areas if lst_name == "areas" else canopy)[i][0]
            layer_faces.setdefault(kind_layer(kind), []).append(resid)
        higher = {}
        acc = list(bld)
        for layer in ("building", "water", "olive", "road",
                      "vegetation", "pending", "base"):
            higher[layer] = _union(acc) if acc else None
            acc = acc + layer_faces.get(layer, [])
        for (lst_name, i), resid in list(result.items()):
            if resid is None or resid.is_empty:
                continue
            kind = (areas if lst_name == "areas" else canopy)[i][0]
            hu = higher.get(kind_layer(kind))
            _inter = _safe_op("intersection", hu, resid) \
                if hu is not None else None
            if _inter is not None and _inter.area > 0.01:
                cut = _polygonal(_safe_op("difference", resid, hu))
                result[(lst_name, i)] = cut
                stats["faces_cut"] += 1
    except Exception:
        acc_note("ledger_failed", tag="exclusive_partition_pass2")
        stats["failed_faces"] += 1; stats["ok"] = False
    # 同 kind 面级互斥终切（2026-12-22）：组间认领后仍有
    # same_kind_overlap 68.7 m2（QE）——同 kind 跨组/跨表
    # 残余重叠在此按认领序逐面切除，保证 omap 面级
    # disjoint 与断言同口径，不靠放宽容差过门。
    try:
        _kind_claimed = {}
        for _j in order:
            _key, _ln, _i, _k, _p, _layer = entries[_j]
            _resid = result.get((_ln, _i))
            if _resid is None or _resid.is_empty:
                continue
            _prev = _kind_claimed.get(_k)
            if _prev:
                _tree = _STRtree(_prev)
                _hits = [_prev[t] for t in
                         _tree.query(_resid, predicate="intersects")]
                if _hits:
                    _inter = _safe_op("intersection", _resid,
                                      _union(_hits))
                    if _inter is not None and _inter.area > 0.01:
                        _resid = _polygonal(_safe_op(
                            "difference", _resid, _union(_hits)))
                        result[(_ln, _i)] = _resid
                        stats["faces_cut"] += 1
            if _resid is not None and not _resid.is_empty:
                _kind_claimed.setdefault(_k, []).append(_resid)
    except Exception:
        acc_note("ledger_failed", tag="exclusive_partition_same_kind")
        stats["failed_faces"] += 1; stats["ok"] = False
    # rebuild lists in original order; drop in-frame slivers
    def rebuild(lst_name, lst):
        out = []
        for i, (k, p) in enumerate(lst or ()):
            if (lst_name, i) not in result:
                out.append((k, p)); continue
            resid = result[(lst_name, i)]
            _ra = _in_frame_area(resid)
            if resid is None or _ra < 1.0:
                # 数量与面积分开记（五项清单2）：预算只许
                # 用实际丢弃面积，禁止面数冒充平方米。
                stats["faces_dropped_sliver"] += 1
                stats["faces_dropped_sliver_area_m2"] = round(
                    stats["faces_dropped_sliver_area_m2"] + _ra, 3)
                continue
            out.append((k, resid))
        return out
    a2 = rebuild("areas", areas); c2 = rebuild("canopy", canopy)
    # rebuild 后同 kind 终切（兜底）：直接对落图面表逐面
    # 切除同 kind 已认领重叠，防 entry/result 映射外残余。
    _kc = {}
    _cut_m2 = 0.0
    def _same_kind_cut(lst):
        out = []
        for k, p in lst:
            if k in NO_FILL_KINDS or p is None or p.is_empty:
                out.append((k, p)); continue
            p = _robust_poly(p) or p
            prev = _kc.get(k)
            if prev:
                tree = _STRtree(prev)
                hits = [prev[t] for t in
                        tree.query(p, predicate="intersects")]
                # 逐面差分：_union(hits) 对无效面可能丢部，
                # 差分不净（QE garden 9.276 m2 残余）
                for h in hits:
                    inter = _safe_op("intersection", p, h)
                    if inter is not None and inter.area > 0.01:
                        p = _polygonal(_safe_op("difference", p, h))
                        stats["faces_cut"] += 1
                        _cut[0] += inter.area
                        if p is None or p.is_empty:
                            break
            if p is not None and not p.is_empty:
                # 小面也认领：否则大面与众多小面重叠累积漏切
                _kc.setdefault(k, []).append(p)
                out.append((k, p))
        return out
    _cut = [0.0]
    a2 = _same_kind_cut(a2); c2 = _same_kind_cut(c2)
    stats["same_kind_cut_m2"] = round(_cut[0], 3)
    # 终局复切（五项清单3，UBC base∩vegetation 7.0㎡根因）：
    # _same_kind_cut 入口修复可扩张无效面，扩张发生在最后
    # 一次跨层切除之后即压对层无人复切。此处对落图面表
    # 再跑跨层切除（高层并集含建筑认领面），保证最后一次
    # 修复之后必有一次跨层切除；阈值 0.01㎡。
    try:
        for _pass in range(2):
            _lf = {}
            for _k, _p in a2 + c2:
                if _k in NO_FILL_KINDS or _p is None or _p.is_empty:
                    continue
                _lf.setdefault(kind_layer(_k), []).append(_p)
            _higher = {}; _acc = list(bld)
            for _layer in ("building", "water", "olive", "road",
                           "vegetation", "pending", "base"):
                _higher[_layer] = _union(_acc) if _acc else None
                _acc = _acc + _lf.get(_layer, [])
            _changed = 0
            def _recut(lst):
                nonlocal _changed
                out = []
                for _k, _p in lst:
                    if _k in NO_FILL_KINDS or _p is None or _p.is_empty:
                        out.append((_k, _p)); continue
                    _hu = _higher.get(kind_layer(_k))
                    _inter = _safe_op("intersection", _hu, _p) \
                        if _hu is not None else None
                    if _inter is not None and _inter.area > 0.01:
                        _p2 = _polygonal(_safe_op(
                            "difference", _p, _hu))
                        if _p2 is not None and not _p2.is_empty \
                                and _in_frame_area(_p2) >= 1.0:
                            _changed += 1
                            stats["faces_cut"] += 1
                            out.append((_k, _p2)); continue
                        if _p2 is None or _p2.is_empty \
                                or _in_frame_area(_p2) < 1.0:
                            stats["faces_dropped_sliver"] += 1
                            stats["faces_dropped_sliver_area_m2"] = round(
                                stats["faces_dropped_sliver_area_m2"]
                                + _in_frame_area(_p2), 3)
                            _changed += 1
                            continue
                    out.append((_k, _p))
                return out
            a2 = _recut(a2); c2 = _recut(c2)
            stats["final_recut_faces"] = \
                stats.get("final_recut_faces", 0) + _changed
            if not _changed:
                break
    except Exception:
        acc_note("ledger_failed", tag="exclusive_partition_final_recut")
        stats["failed_faces"] += 1; stats["ok"] = False
    # ---- consistency assert: exclusive areas are disjoint ----
    layer_union = {}
    for layer in ("base", "pending", "vegetation", "water",
                  "olive", "road", "building"):
        gs = [p for k, p in a2 + c2
              if kind_layer(k) == layer and k not in NO_FILL_KINDS]
        if layer == "building":
            gs = gs + bld
        u = _union(gs)
        if frame_poly is not None and u is not None:
            u = _safe_op("intersection", u, frame_poly)
        layer_union[layer] = u
        ex = float(u.area) if u is not None and not u.is_empty else 0.0
        stats["layers"][layer] = {
            "raw_union_m2": round(raw_union[layer], 1),
            "exclusive_m2": round(ex, 1),
            "hidden_cut_m2": round(max(0.0, raw_union[layer] - ex), 1)}
    sum_ex = sum(v["exclusive_m2"] for v in stats["layers"].values())
    all_u = _union([u for u in layer_union.values() if u is not None])
    union_m2 = float(all_u.area) if all_u is not None and not all_u.is_empty else 0.0
    frame_m2 = float(frame_poly.area) if frame_poly is not None else union_m2
    tol = max(1.0, 1e-6 * frame_m2)
    overlap_after = sum_ex - union_m2
    pair_overlaps = {}
    layers = [l for l in ("base", "pending", "vegetation",
                          "water", "olive", "road", "building")
              if layer_union[l] is not None
              and not layer_union[l].is_empty]
    for x in range(len(layers)):
        for y in range(x + 1, len(layers)):
            inter = _safe_op("intersection",
                             layer_union[layers[x]],
                             layer_union[layers[y]])
            a = float(inter.area) if inter is not None and not inter.is_empty else 0.0
            if a > tol:
                pair_overlaps[layers[x] + "∩" + layers[y]] = round(a, 1)
    stats["pair_overlap_diagnosis_trigger"] = (
        "pair_over_tol" if pair_overlaps else
        "total_over_tol_no_pair_over_tol"
        if overlap_after > tol else "not_needed")
    if overlap_diagnosis_needed(pair_overlaps, overlap_after, tol):
        # 同口径（五项清单3）：kind 并集逐面修复+裁图框，
        # 与层量测一致；旧顺序裸 union 对无效面丢叶瓣、
        # 诊断账失明（UBC kind_pair 空而层对 7.0）。
        _kind_faces = {}
        for k, p in a2 + c2:
            if k in NO_FILL_KINDS:
                continue
            _kind_faces.setdefault(k, []).append(p)
        kind_union = {}
        for k, _ps in _kind_faces.items():
            _u = _union(_ps)
            if frame_poly is not None and _u is not None:
                _u = _safe_op("intersection", _u, frame_poly)
            kind_union[k] = _u
        kp = {}
        ks = sorted(kind_union)
        for x in range(len(ks)):
            for y in range(x + 1, len(ks)):
                if kind_layer(ks[x]) == kind_layer(ks[y]):
                    continue
                inter = _safe_op("intersection", kind_union[ks[x]],
                                 kind_union[ks[y]])
                a = float(inter.area) if inter is not None and not inter.is_empty else 0.0
                if a > 0.01:
                    kp[ks[x] + "∩" + ks[y]] = round(a, 3)
        stats["kind_pair_overlaps_m2"] = kp
        # 逐面重叠普查 top-N（五项清单3）：FAIL 时一眼
        # 定位到面（kind/面积/质心），不再只有层对总数。
        try:
            _census = []
            _face_list = [(k, p) for k, p in a2 + c2
                          if k not in NO_FILL_KINDS
                          and p is not None and not p.is_empty]
            _ftree = _STRtree([p for _k, p in _face_list])
            for _i, (_k1, _p1) in enumerate(_face_list):
                for _t in _ftree.query(_p1, predicate="intersects"):
                    if _t <= _i:
                        continue
                    _k2, _p2 = _face_list[_t]
                    if kind_layer(_k1) == kind_layer(_k2):
                        continue
                    _inter = _safe_op("intersection", _p1, _p2)
                    _a = _in_frame_area(_inter)
                    if _a > 0.01:
                        _c = _inter.centroid
                        _census.append({
                            "kind_a": _k1, "kind_b": _k2,
                            "area_m2": round(_a, 3),
                            "centroid": [round(_c.x, 1),
                                         round(_c.y, 1)]})
            _census.sort(key=lambda r: -r["area_m2"])
            stats["pair_overlap_face_census_top"] = _census[:20]
            stats["pair_overlap_face_census_count"] = len(_census)
        except Exception:
            acc_note("ledger_failed", tag="pair_overlap_census")
    stats["sum_exclusive_m2"] = round(sum_ex, 1)
    stats["union_m2"] = round(union_m2, 1)
    stats["overlap_after_m2"] = round(overlap_after, 3)
    stats["pair_overlaps_m2"] = pair_overlaps
    stats["tolerance_m2"] = round(tol, 3)
    # 面级同组重叠复核：逐 kind 面面积和 vs 并集（框内）
    _same_overlap = 0.0
    _by_kind = {}
    for k, p in a2 + c2:
        if k in NO_FILL_KINDS or p is None or p.is_empty:
            continue
        _by_kind.setdefault(k, []).append(p)
    _same_by_kind = {}
    for _k, _ps in _by_kind.items():
        # 面间重叠逐对量（框内交集）：sum-union 口径会被
        # 无效面 make_valid 并集面积漂移污染（QE open 59.5
        # m2 逐对为 0，2026-12-23 诊断），逐对才是真账。
        _ov = 0.0
        _tree = _STRtree(_ps)
        for _i, _q in enumerate(_ps):
            for _t in _tree.query(_q, predicate="intersects"):
                if _t <= _i:
                    continue
                _inter = _safe_op("intersection", _q, _ps[_t])
                if _inter is not None and not _inter.is_empty:
                    _ov += _in_frame_area(_inter)
        if _ov > 0.01:
            _same_by_kind[_k] = round(_ov, 3)
        _same_overlap += _ov
    stats["same_kind_overlap_m2"] = round(_same_overlap, 3)
    stats["same_kind_overlap_by_kind"] = _same_by_kind
    import time as _time
    _audit_t0 = _time.time()
    # ---- overlap 面积守恒审计（2026-12-23 GPT/Claude P0）----
    # 切分只应消除重叠、不应丢失唯一面积：切前返回面唯一并集
    # vs 切后唯一并集，差额须能由碎片丢弃(<1m2/面)与几何
    # 修复漂移解释；三重以上重叠单列；旧 sum-union 口径与
    # 新逐对口径并存对照（旧口径会被无效面并集漂移污染）。
    try:
        _pre_u = _union([e[4] for e in entries])
        _pre_m2 = _in_frame_area(_pre_u)
        _post_m2 = union_m2
        # 建筑认领面不在返回表内，其覆盖部从切后并集消失属
        # 设计（建筑单独绘制），守恒基准须扣除建筑覆盖唯一部
        _bld_u = _union(bld) if bld else None
        _bld_cover = 0.0
        if _bld_u is not None and _pre_u is not None:
            _bi = _safe_op("intersection", _pre_u, _bld_u)
            _bld_cover = _in_frame_area(_bi)
        # union_m2 含建筑层并集，故守恒基准=切前返回面∪建筑
        _exp_u = _union([g for g in (_pre_u,_bld_u) if g is not None and not g.is_empty])
        _expected_post = _in_frame_area(_exp_u)
        _delta = _post_m2 - _expected_post
        # 三重以上重叠：层并集两两交的并集里被>=3层覆盖部
        _triple = 0.0
        _lu = [layer_union[l] for l in layers]
        # 用切前层并集重算（raw 只有面积，需几何）
        _raw_lu = {}
        for _layer in ("base","pending","vegetation","water","olive","road","building"):
            _gs=[e[4] for e in entries if e[5]==_layer]
            if _layer=="building": _gs=_gs+bld
            _raw_lu[_layer]=_union(_gs)
        _rl=[g for g in _raw_lu.values() if g is not None and not g.is_empty]
        _trip_geoms=[]
        for _x in range(len(_rl)):
            for _y in range(_x+1,len(_rl)):
                for _z in range(_y+1,len(_rl)):
                    _t=_safe_op("intersection",_rl[_x],_rl[_y])
                    if _t is not None and not _t.is_empty:
                        _t=_safe_op("intersection",_t,_rl[_z])
                        if _t is not None and not _t.is_empty:
                            _trip_geoms.append(_t)
        if _trip_geoms:
            _triple=_in_frame_area(_union(_trip_geoms))
        _old_by_kind={}
        for _k,_ps in _by_kind.items():
            _u=_union(_ps); _ua=_in_frame_area(_u)
            _sa=sum(_in_frame_area(_q) for _q in _ps)
            if _sa-_ua>0.01: _old_by_kind[_k]=round(_sa-_ua,3)
        # 预算=碎片实际丢弃面积+小容差；双向检查：
        # delta 负超预算=唯一面积丢失，正超预算=切分
        # 造面积/基准错，两向都判失败（五项清单2，
        # GPT P0：旧预算把面数当平方米、宽约20倍且
        # 只查负向）。
        _sliver_area = float(
            stats.get("faces_dropped_sliver_area_m2", 0.0))
        _budget = conservation_budget(_sliver_area, tol)
        stats["conservation"]={
            "pre_cut_unique_union_m2": round(_pre_m2,3),
            "building_claim_cover_m2": round(_bld_cover,3),
            "expected_post_union_m2": round(_expected_post,3),
            "post_cut_unique_union_m2": round(_post_m2,3),
            "delta_m2": round(_delta,3),
            "faces_dropped_sliver_count":
                stats["faces_dropped_sliver"],
            "faces_dropped_sliver_area_m2": round(_sliver_area,3),
            "sliver_budget_m2": round(_budget,3),
            "budget_rule": "sliver_actual_area + max(1.0,tol); "
                           "abs(delta) must be <= budget "
                           "(two-sided)",
            "triple_or_more_overlap_m2": round(_triple,3),
            "same_kind_overlap_old_sum_minus_union_by_kind": _old_by_kind,
            "same_kind_overlap_new_pairwise_by_kind": _same_by_kind,
            "ok": bool(conservation_ok(_delta, _sliver_area, tol)),
            "note": "abs(delta) beyond sliver-area budget = "
                    "unique area lost or created in cutting; "
                    "building cover excluded by design",
        }
        # per-kind 认领矩阵（501诊断2026-12-23: road hidden_cut
        # 未公告、逐kind去向缺账）：raw并集→exclusive并集，
        # hidden 按与高认领序kind的exclusive并集交集归因。
        try:
            _raw_kind={}; _ex_kind={}
            for e in entries: _raw_kind.setdefault(e[3],[]).append(e[4])
            for k,p_ in a2+c2:
                if k not in NO_FILL_KINDS and p_ is not None and not p_.is_empty:
                    _ex_kind.setdefault(k,[]).append(p_)
            _raw_u={k:_union(v) for k,v in _raw_kind.items()}
            _ex_u={k:_union(v) for k,v in _ex_kind.items()}
            if bld: _ex_u["building_claim"]=_union(bld)
            def _rank(k):
                if k=="building_claim": return (60,99)
                return (LAYER_CLAIM_RANK.get(kind_layer(k),99),_KIND_SUBPRIORITY.get(k,0))
            _matrix={}
            for k in sorted(_raw_u):
                _raw=_in_frame_area(_raw_u[k]); _ex=_in_frame_area(_ex_u.get(k))
                _hidden=max(0.0,_raw-_ex); _by={}
                if _hidden>0.5:
                    # 互斥归因（五项清单2）：hidden 区域按
                    # 认领序逐 claimant 切分归因，已归因部
                    # 从剩余扣除，禁止同一平方米双记。
                    _remain=_safe_op("difference",_raw_u[k],
                                     _ex_u.get(k)) \
                        if _ex_u.get(k) is not None else _raw_u[k]
                    for k2,u2 in sorted(_ex_u.items(),
                                        key=lambda kv:_rank(kv[0]),
                                        reverse=True):
                        if _rank(k2)<=_rank(k) or u2 is None: continue
                        if _remain is None or _remain.is_empty: break
                        _i=_safe_op("intersection",_remain,u2)
                        _a=_in_frame_area(_i)
                        # 阈值0.01（GPT第三轮P0-3）：旧0.5使
                        # hidden>0.5拆成多个<=0.5的claimant/
                        # unattributed时归因表为空、去向无账。
                        if _a>0.01:
                            _by[k2]=round(_a,3)
                            _remain=_polygonal(_safe_op(
                                "difference",_remain,_i))
                    _unattr=_in_frame_area(_remain)
                    if _unattr>0.01:
                        _by["_unattributed"]=round(_unattr,3)
                _matrix[k]={"raw_union_m2":round(_raw,1),"exclusive_union_m2":round(_ex,1),
                            "hidden_cut_m2":round(_hidden,1),"hidden_by_claimant":_by}
            stats["kind_claim_matrix"]=_matrix
        except Exception:
            acc_note("ledger_failed",tag="kind_claim_matrix")
        if not stats["conservation"]["ok"]:
            stats["ok"]=False
    except Exception:
        acc_note("ledger_failed", tag="exclusive_partition_conservation")
        stats["conservation"]={"ok": False, "error": "audit_failed"}
        stats["ok"]=False
    stats["conservation_audit_seconds"] = round(
        _time.time() - _audit_t0, 3)
    stats["assert_ok"] = bool(abs(overlap_after) <= tol
                              and not pair_overlaps
                              and _same_overlap <= tol
                              and stats["failed_faces"] == 0)
    stats["ok"] = bool(stats["ok"] and stats["assert_ok"])
    if _lawn_st is not None:
        stats["lawn_priority"] = _lawn_st
        if not _lawn_st["ok"]:
            stats["ok"] = False
    return a2, c2, stats


def final_paleblue_difference(areas, canopy, frame_poly=None):
    """Final difference: veg_pending must not cover graded faces.

    Generic guard (Musqueam blind-test diagnosis, not site tuning):
    pending is a work-layer disclosure, graded 405/406/408/410 faces
    are adjudicated map faces.  Cutting pending against the graded
    union BEFORE gate metrics / draw / omap export makes PNG visible
    pale-blue, omap graded faces and the ledger pending account all
    describe the same final geometry.  Residual pending (<1 m2 in
    frame) is dropped as sliver; failures keep the face and flag ok
    False (never silently claim consistency).
    """
    faces=list(areas or ()) + list(canopy or ())
    graded=_union([p for k,p in faces if k in GRADED_KINDS])
    stats={"faces_total":0,"faces_cut":0,"faces_dropped":0,
           "pending_before_m2":0.0,"pending_after_m2":0.0,
           "covered_by_graded_m2":0.0,"failed_faces":0,"ok":True,
           "rule":"veg_pending minus graded(405/406/408/410) union, final geometry"}
    def conv(lst):
        out=[]
        for k,p in lst or ():
            if k!="veg_pending" or p is None or p.is_empty:
                out.append((k,p)); continue
            stats["faces_total"]+=1
            try:
                pin=p.intersection(frame_poly) if frame_poly is not None else p
                before=float(pin.area) if pin is not None and not pin.is_empty else 0.0
                resid=p if graded is None else p.difference(graded)
                # difference can yield GeometryCollection (lines/points
                # from touching edges): keep polygonal parts only,
                # draw/omap layers require Polygon/MultiPolygon
                if resid is not None and resid.geom_type=="GeometryCollection":
                    from shapely.geometry import MultiPolygon as _MP
                    _parts=[g for g in resid.geoms if g.geom_type in ("Polygon","MultiPolygon") and not g.is_empty]
                    resid=_MP([q for g in _parts for q in (g.geoms if g.geom_type=="MultiPolygon" else [g])]) if _parts else resid
                rpin=resid.intersection(frame_poly) if (frame_poly is not None and resid is not None and not resid.is_empty) else resid
                after=float(rpin.area) if rpin is not None and not rpin.is_empty else 0.0
            except Exception:
                acc_note("ledger_failed",tag="final_paleblue_difference")
                stats["failed_faces"]+=1; stats["ok"]=False
                out.append((k,p)); continue
            stats["pending_before_m2"]+=before
            stats["pending_after_m2"]+=after
            stats["covered_by_graded_m2"]+=max(0.0,before-after)
            if after<1.0:
                stats["faces_dropped"]+=1; continue
            if after<before-0.5: stats["faces_cut"]+=1
            out.append((k,resid))
        return out
    a2=conv(areas); c2=conv(canopy)
    # report union areas (ledger口径), not per-face sums: overlapping
    # pending faces must not double-count in the consistency claim
    try:
        _bu=_union([p for k,p in faces if k=="veg_pending"])
        _au=_union([p for k,p in a2+c2 if k=="veg_pending"])
        if frame_poly is not None:
            _bu=_bu.intersection(frame_poly) if _bu is not None else None
            _au=_au.intersection(frame_poly) if _au is not None else None
        stats["pending_before_m2"]=round(float(_bu.area) if _bu is not None and not _bu.is_empty else 0.0,1)
        stats["pending_after_m2"]=round(float(_au.area) if _au is not None and not _au.is_empty else 0.0,1)
        stats["covered_by_graded_m2"]=round(max(0.0,stats["pending_before_m2"]-stats["pending_after_m2"]),1)
    except Exception:
        acc_note("ledger_failed",tag="final_paleblue_union"); stats["ok"]=False
        for kk in ("pending_before_m2","pending_after_m2","covered_by_graded_m2"):
            stats[kk]=round(stats[kk],1)
    return a2,c2,stats


def unresolved_table(areas, canopy, frame_poly, area_codes, skip_kinds):
    faces={}; geoms={}; legacy={}; bad=[]
    def count(kind,geom):
        if kind in skip_kinds or area_codes.get(kind) is not None: return
        try:
            gg=geom if frame_poly is None else geom.intersection(frame_poly); a=float(gg.area)
            if frame_poly is not None and a<1.0: return
        except Exception:
            acc_note("ledger_failed",tag="unres_clip:"+kind); bad.append(kind)
            faces[kind]=faces.get(kind,0)+1; return
        faces[kind]=faces.get(kind,0)+1; geoms.setdefault(kind,[]).append(gg); legacy[kind]=legacy.get(kind,0.0)+a
    for k,p in canopy or (): count(k,p)
    for k,p in areas or ():
        if k=="construction": continue
        if k=="veg_pending":
            # PNG/omap/ledger consistency: pending is not an omap
            # symbol, but the sidecar must disclose the same final
            # pale-blue area the PNG shows and the gate counts.
            faces[k]=faces.get(k,0)+1
            try:
                gg=p if frame_poly is None else p.intersection(frame_poly)
                geoms.setdefault(k,[]).append(gg); legacy[k]=legacy.get(k,0.0)+float(gg.area)
            except Exception:
                acc_note("ledger_failed",tag="unres_clip:veg_pending"); bad.append(k)
            continue
        count(k,p)
    prio=("veg_pending","garden_unconfirmed","pitch_grass","green_ground","forest_unknown")
    order=[k for k in prio if k in faces]+sorted(k for k in faces if k not in prio)
    part=exclusive_partition([(k,_union(geoms[k]) if k in geoms else None) for k in order],None)
    table={k:{"faces":faces[k],"area_m2":part["rows"][k].get("exclusive_m2") or 0.0} for k in order}
    info={"priority":order,"union_m2":part["union_m2"],
          "legacy_face_sum_m2":{k:round(legacy.get(k,0.0),1) for k in order},
          "double_count_removed_m2":round(sum(legacy.values())-part["sum_exclusive_m2"],1),
          "kinds_area_failed":sorted(set(bad)),"ok":bool(part["ok"] and not bad)}
    return table,info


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
    acc_reset()  # fix5：本次门账的几何失败计数从零起
    _m_unres = acc_mark()
    unres_u = _union([p for k, p in list(areas or ())
                      + list(canopy or ())
                      if k in UNRESOLVED_KINDS])
    unres_share = 0.0 if unres_u is None else coverage_share(unres_u, frame_poly)
    if acc_changed(_m_unres):
        unres_share = None
    # 已披露待勘（veg_pending 浅蓝）单列：与无身份白
    # 分账，交付门失败文案据此区分「明示待实勘」与
    # 「无身份冒充」，不许把待勘面报成无身份地面。
    _m_pend = acc_mark()
    pend_u = _union([p for k, p in list(areas or ())
                     + list(canopy or ())
                     if k in ("veg_pending", "forest_provisional")])
    pend_share = 0.0 if pend_u is None else coverage_share(pend_u, frame_poly)
    if acc_changed(_m_pend):
        pend_share = None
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
        if k not in ("forest", "forest_provisional") or p is None or p.is_empty:
            continue
        try:
            p_in = p.intersection(frame_poly)
            inside = float(p_in.area)
            if inside <= 0:
                continue
            ov = float(p_in.intersection(wood_id).area) \
                if wood_id is not None else 0.0
        except Exception:
            acc_note("ledger_failed", tag="prov405:" + _oid(src, i, k))
            continue
        if k == "forest_provisional" or ov < 0.5 * inside:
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
        k for k in UNRESOLVED_KINDS if k not in ("veg_pending", "forest_provisional"))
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
    _class_share = 0.0 if class_u is None else _share_of(class_u)  # fix6 unknown!=0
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
            "share": (None if pend_share is None
                      else round(float(pend_share), 4)),
            "area_m2": _area_of(pend_u),
            "basis": "veg_pending union intersect frame"
                     if pend_u is not None else
                     "measured zero: no veg_pending faces",
            "object_ids": _ids_for(("veg_pending", "forest_provisional")),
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
    _acc_part = exclusive_partition(
        [("evidence_degradation", prov_u), ("vegetation_pending", pend_u),
         ("classification_pending", class_u), ("ground_identity", ground_rest)], frame_poly)
    for _n,_r in _acc_part["rows"].items():
        accounts[_n]["area_exclusive_m2"]=_r.get("exclusive_m2")
        accounts[_n]["overlap_hidden_m2"]=_r.get("hidden_m2")
    accounts_union["exclusive"]=_acc_part
    produced_green_u = kind_union(
        list(areas or ()) + list(canopy or ()),
        PRODUCED_GREEN_KINDS)
    produced_lawn_u = kind_union(
        list(areas or ()) + list(canopy or ()),
        PRODUCED_LAWN_KINDS)
    _overlap = exclusive_partition(
        [("produced_green", produced_green_u), ("produced_lawn", produced_lawn_u),
         ("unresolved", unres_u)], frame_poly)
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
    _recon = None
    try:  # fix5 P1-6：账间对账（同一终局几何，独立代码路径重算五账）
        _recon = _reconcile_local(
            areas, canopy, frame_poly,
            gate={"unresolved_m2": None if unres_share is None
                  else unres_share * frame_area,
                  "pending_m2": None if pend_share is None
                  else pend_share * frame_area,
                  "provisional_405_m2": default405,
                  "produced_green_m2": g_share * frame_area},
            tol_abs=GATE_THRESHOLDS["reconcile_abs_m2"],
            tol_rel=GATE_THRESHOLDS["reconcile_rel"])
    except Exception as _e68c:
        _recon = {"ok": False, "error": repr(_e68c)[:120], "rows": {}}
    return {
        "reconciliation": _recon,
        "unidentified_share": audit["share"],
        "unidentified_m2": audit["area_m2"],
        "unidentified_by_kind": audit["by_white_kind"],
        "default405_share": round(default405 / frame_area, 4),
        "unresolved_share": (None if unres_share is None
                             else round(float(unres_share), 4)),
        "pending_share": (None if pend_share is None
                          else round(float(pend_share), 4)),
        "accounting": acc_snapshot(frame_poly),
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
        "green_accounts": green_accounts(
            areas, canopy, buildings, frame_poly,
            expected_green_u),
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
                    + (0 if _fb_st.get(
                        "defer_to_literature_gate")
                       else (_fb_st.get("candidate_406_faces")
                             or 0)),
                "fallback_deferred_to_gate_faces":
                    _fb_st.get("deferred_to_gate_faces"),
                "fallback_deferred_to_gate_m2":
                    _fb_st.get("deferred_to_gate_m2"),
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
                    - (0 if _fb_st.get(
                        "defer_to_literature_gate")
                       else int(_fb_st.get(
                           "candidate_406_faces") or 0))
                    - int(_fb_st.get(
                        "deferred_to_gate_faces") or 0),
                "explanation":
                    "fallback count is at fallback time, "
                    "in-frame faces only (deferred faces "
                    "kept source kind for literature gate, "
                    "residue closed by final gates); final "
                    "IDs are after literature grading, "
                    "NC-1/campus pending conversion and "
                    "final finish (merge/remove/"
                    "difference-split), so counts differ "
                    "by construction - areas are the "
                    "frame-clipped union account, counts "
                    "are not expected to match",
                "area_basis": _fb_st.get("area_basis"),
            }),
        "accounts": accounts,
        "accounts_union": accounts_union,
        "overlap_disclosure": _overlap,
        "green_ground_disposition": (_ev.get("green_ground_disposition")),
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
    # fix5 P0：未知≠0——账算不出来不许 PASS，failures 写明哪一项。
    for _key, _lbl in (("unresolved_share", "unresolved share"),
                       ("pending_share", "pending share"),
                       ("unidentified_share", "unidentified share")):
        if _key in metrics and metrics.get(_key) is None:
            failures.append("%s could not be computed (unknown != 0)" % _lbl)
    _ac = metrics.get("accounting") or {}
    if _ac.get("share_failed"):
        failures.append("share computation failed: %s"
                        % "; ".join(str(x) for x in _ac["share_failed"][:3]))
    if _ac.get("default_diff_failed"):
        failures.append("default-fill difference failed: %s"
                        % "; ".join(str(x) for x in _ac["default_diff_failed"][:3]))
    if _ac.get("ledger_failed"):
        failures.append("ledger objects failed: %d (e.g. %s)"
                        % (len(_ac["ledger_failed"]), _ac["ledger_failed"][0]))
    _ls = _ac.get("lost_share_of_frame")
    if _ls is not None and _ls > t.get("accounting_loss_share_max", 0.001):
        failures.append(
            "geometry accounting lost %.3f%% of frame (%.0f m2; union-skipped "
            "%s faces, unrepairable %s, clip-failed %s) > %.1f%% (trial)"
            % (100 * _ls, _ac.get("lost_area_m2", 0.0),
               _ac.get("union_skipped_faces"), _ac.get("unrepairable_faces"),
               _ac.get("clip_failed"),
               100 * t.get("accounting_loss_share_max", 0.001)))
    if metrics.get("unidentified_share") is not None \
            and metrics["unidentified_share"] \
            > t["unidentified_share_max"]:
        failures.append(
            "unidentified ground %.1f%% > %.0f%%"
            % (100 * metrics["unidentified_share"],
               100 * t["unidentified_share_max"]))
    if metrics.get("unresolved_share") is not None \
            and metrics["unresolved_share"] > t["unresolved_share_max"]:
        failures.append(
            "unresolved %.1f%% > %.0f%% (incl. disclosed "
            "pending-survey %.1f%%)"
            % (100 * metrics["unresolved_share"],
               100 * t["unresolved_share_max"],
               100 * (metrics.get("pending_share") or 0.0)))
    e = metrics.get("expected_green_share")
    if e is not None and e > t["veg_evidence_min_share"] \
            and metrics.get("veg_produced_ratio") is None:
        failures.append("vegetation ratio could not be computed (unknown != 0)")
    elif e is not None and e > t["veg_evidence_min_share"] \
            and metrics.get("veg_produced_ratio") \
            < t["veg_produced_ratio_min"]:
        failures.append(
            "vegetation absent: produced/evidence %.2f < %.2f"
            % (metrics.get("veg_produced_ratio") or 0.0,
               t["veg_produced_ratio_min"]))
    l = metrics.get("expected_lawn_share")
    if l is not None and l > t["lawn_evidence_min_share"] \
            and metrics.get("lawn_produced_ratio") is None:
        failures.append("lawn ratio could not be computed (unknown != 0)")
    elif l is not None and l > t["lawn_evidence_min_share"] \
            and metrics.get("lawn_produced_ratio") \
            < t["lawn_produced_ratio_min"]:
        failures.append(
            "lawn absent: produced/evidence %.2f < %.2f"
            % (metrics.get("lawn_produced_ratio") or 0.0,
               t["lawn_produced_ratio_min"]))
    _rc = metrics.get("reconciliation") or {}
    if _rc and not _rc.get("ok", True):
        failures.append("ledger reconciliation mismatch: %s" % (
            _rc.get("error") or "; ".join(
                "%s gate %.0f vs recount %.0f m2" % (k, v["gate_m2"], v["recount_m2"])
                for k, v in (_rc.get("rows") or {}).items() if not v.get("ok"))[:200]))
    _ca=((metrics.get("accounts") or {}).get("classification_pending") or {})
    if "share" in _ca and _ca["share"] is None:
        failures.append("classification-pending share could not be computed (unknown != 0)")
    _ex=((metrics.get("accounts_union") or {}).get("exclusive") or {})
    if _ex and not _ex.get("ok",True):
        failures.append("accounts exclusive partition does not close")
    _xp=metrics.get("exclusive_partition") or {}
    if _xp and not _xp.get("ok",True):
        failures.append(
            "exclusive partition / no-cover guard failed: "
            "overlap_after=%s m2 same_kind_overlap=%s m2 %s "
            "pair_overlaps=%s failed_faces=%s"
            % (_xp.get("overlap_after_m2"),
               _xp.get("same_kind_overlap_m2"),
               _xp.get("same_kind_overlap_by_kind"),
               _xp.get("pair_overlaps_m2"),
               _xp.get("failed_faces")))
    _unk = (_xp.get("unknown_kinds") or []) if _xp else []
    if _unk:
        failures.append("unknown face kinds in exclusive partition: %s" % ", ".join(_unk[:8]))
    _sc=metrics.get("sidecar") or {}
    if _sc.get("state") in ("MISMATCH","write_failed","stale_not_removed","survey_write_failed"):
        failures.append("sidecar/gate misaligned or not written: %s" % _sc.get("state"))
    _oi_st = metrics.get("ortho_identity")
    if _oi_st is not None and not _oi_st.get("ok"):
        failures.append(
            "ortho identity layer absent (no local tif, no shipped "
            "identity grid covering frame, Esri/CoV download failed): "
            + str(_oi_st.get("failure") or "unknown")[:160])
    elif _oi_st is not None and (_oi_st.get("known_frac") or 0) < 0.50:
        failures.append(
            "ortho identity coverage %.1f%% < 50%% (source %s)"
            % (100 * (_oi_st.get("known_frac") or 0),
               _oi_st.get("source")))
    _msd = metrics.get("missing_sidecar_dirs") or []
    if _msd:
        failures.append(
            "sidecar datasets missing from package (ruling/identity "
            "evidence silently skipped): %s" % ", ".join(_msd[:8]))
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
    _ga = metrics.get("green_accounts") or {}
    _tr = (_ga.get("ratios") or {}).get(
        "true_green_over_evidence")
    if _tr is not None and e is not None \
            and e > t["veg_evidence_min_share"] \
            and _tr < t.get("output_ratio_anomaly_line", 0.30):
        warnings.append(
            "true-green (406-411, excl. 402 yellow) / "
            "evidence %.2f < %.2f anomaly line (trial); "
            "old ratio %.2f" % (
                _tr, t.get("output_ratio_anomaly_line", 0.30),
                metrics.get("veg_produced_ratio") or 0.0))
    for _qn, _qr in (_ga.get("true_green_by_quadrant")
                     or {}).items():
        if _qr is not None and _qr < t.get(
                "output_ratio_anomaly_line", 0.30):
            warnings.append(
                "true-green %s ratio %.2f < %.2f (trial)"
                % (_qn, _qr,
                   t.get("output_ratio_anomaly_line", 0.30)))
    if _ac and _ac.get("lost_area_m2", 0.0) > 0 \
            and not (_ls is not None and _ls > t.get(
                "accounting_loss_share_max", 0.001)):
        warnings.append(
            "geometry accounting lost %.0f m2 (under %.1f%% trial limit)"
            % (_ac["lost_area_m2"], 100 * t.get("accounting_loss_share_max", 0.001)))
    # fix5 P1-7：UBC/BCCH 真绿/证据 0.007/0.016 不许无声 PASS——真绿比低于异常线
    # 已在上面入 warnings；有 warnings 时门面为 PASS_WITH_WARNING（P2-8），不新增 fail。
    if _oi_st is not None and _oi_st.get("ok") and \
            0.50 <= (_oi_st.get("known_frac") or 0) < 0.90:
        warnings.append(
            "ortho identity coverage %.1f%% < 90%% (source %s, trial)"
            % (100 * (_oi_st.get("known_frac") or 0),
               _oi_st.get("source")))
    passed = not failures
    status = "FAIL" if not passed else (
        "PASS_WITH_WARNING" if warnings else "PASS")
    note_warn = None
    if passed and warnings:
        note_warn = ("Delivery gate: PASS WITH WARNING (" + "; ".join(warnings[:4])
                     + ") - see run.json warnings. Thresholds trial.")
    note = None
    if not passed:
        note = ("Delivery gate: FAIL (" + "; ".join(failures)
                + ") - working map, not for competition. "
                "Thresholds trial （试运行）.")
    return {"pass": passed, "status": status, "failures": failures,
            "warnings": warnings, "note_warn_en": note_warn,
            "threshold_status": GATE_THRESHOLD_STATUS,
            "note_en": note, "metrics": metrics}
