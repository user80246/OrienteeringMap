# -*- coding: utf-8 -*-
"""道路–平台融合：终局铺装系统着墨阶段（v6.66 item7）。

根因（v666-work/item7-road-fusion/REPORT.md 诊断量化）：
填充色本已融合（501 带填＝铺装面色，505 差 ΔRGB(1,1,3)），
可见的「不融合」来自边线墨与出口分叉——
- 唯一真融合裁切 ``_fus_clip`` 硬编码 QE 山顶窗
  （stage E −240..100、N −240..40），窗外（全部 UBC）
  套边黑墨整段压进铺装平面；
- 505 两条偏移边线逐段绘制、无交口/平面裁切，穿交口
  内腔、戳进广场口；
- 线符号（506/507 等）不按铺装平面切分，直穿平面；
- 吸收平面门 ≥400 m²（QE 86% 铺装对象在门下），小
  前庭不吸收路口；
- .omap 出口不切分：road_pieces 整段以带边线足迹符号
  （501.19/505.2）导出，铺装面逐对象 501 带边，内部
  接缝（QE 实测 125.8 m）在编辑器里全是黑线，PNG/
  omap 两套几何。

通用机制（一条规则、PNG 与 .omap 共用同一函数集、
无地点窗；QE 山顶只是回归样本）：
1. 可见铺装并集按身份定：paved＋paved_trees 全部面
   （无面积门），减非铺装可见覆盖（_cover_u 既有语义
   原样：除 paved/paved_trees/campus/park 外的全部面类
   ＋冠层记录——被花园/林地/水面/橄榄床体压住的铺装
   只是衬底，其上道路是穿越通路，不吃融合裁切，
   采石场西腿口径）。campus 容器本身不是铺装身份
   （item6：容器地面默认是草坪），不入并集；容器内
   已认领的 paved 面照常入。
2. 边线墨＝表面并集外缘：带套边/填充并集对可见铺装
   差分（全局化旧 _fus_clip）；505 偏移边线对「可见
   铺装 ∪ 他段带面」差分——交口内腔与广场口的边线
   段删除，外缘段保留，路口开口。
3. 线符号按可见铺装切分（面内段止线、出口恢复；
   衬底覆盖段因 plane_vis 已扣覆盖而自动保留）。
4. 豁免只认身份标：独立路廊（plan corridor，rim/走
   廊双边线裁定）不吃平面裁切；501.1 平台边线通道
   （台阶缝/路牙/岛缘，实测细节）永不 blanket 删除，
   只在守关账里单列深置长度供审计；停车岛面保留
   独立对象、岛缘属豁免接缝。532 台阶不切分。
5. .omap 同几何：road_pieces 按同一可见铺装切分
   （面内段不导出为带边足迹线，铺装面本身承载），
   铺装面并合成连通分量对象（内部接缝归零）。

守关（每轮公告、阈值预声明、超限 ⚠ 不静默）：
- 非豁免边线墨深入可见铺装 >0.75 m 的长度 ≤2 m；
- 505 边线深入带面并集 >0.75 m（交口内腔墨）≤2 m；
- .omap 铺装对象内部接缝 ≤0.5 m（岛缘豁免单列）；
- 非豁免墨线端点深置平面内（>0.75 m）＝0（路口
  不闭口）；501.1 深置长度单列（身份豁免、供审计）。

505→501 改判（铺装步道分类）不在本模块：诊断定为
最高 QE 风险、序列在着墨阶段之后，见 IMPLEMENTATION.md
登记（证据与量级已测，待裁定后单独一批）。
"""
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

import kind_sets as _ks

# 铺装身份 kind（无面积门）：paved_trees 是铺装面＋散树
# 点屏（texture_r107 改判），地面身份仍是铺装。
PAVED_KINDS = _ks.TRUE_HARD_KINDS
# 覆盖集豁免 kind：基底容器与铺装类本身在铺装平面处
# 不可见，其重叠不构成「被覆盖」（_cover_u 第十一轮
# kind 判据原样保留）。
COVER_EXEMPT_KINDS = _ks.PAVED_SYSTEM_KINDS + ("park",)

# 守关阈值（预声明；超限公告不拦截出图，与 item6
# 白面审计同口径——账目指明、不得静默交付）。
DEEP_M = 0.75            # 「深入平面」深度判据（m）
DEEP_INK_WARN_M = 2.0    # 非豁免墨深置长度上限
JUNCTION_INK_WARN_M = 2.0
SEAM_WARN_M = 0.5
MOUTH_WARN_N = 0


def _valid_parts(geom):
    """几何 → 有效多边形部件表（无效环修复，不丢面）。

    管线面/带面大量带自交环（验收 omap 实测数百无效
    对象；栽植带保护差分亦产无效面）：单个无效面进
    unary_union 即整集 TopologyException。旧 _union
    返回 None 后，505 边线裁切的邻居并集为空＝整段
    不裁（交口内腔墨 137–520 m 的来源之一）、可见
    铺装覆盖集为空＝衬底铺装冒充可见平面。修复口径
    与 ground_identity._union 同法：make_valid 后取
    多边形部件，绝不因一面无效整集作废。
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
    if g.geom_type == "Polygon":
        return [g] if not g.is_empty else []
    return [q for q in getattr(g, "geoms", [])
            if q.geom_type == "Polygon" and not q.is_empty]


def _union(polys):
    """多边形并集（无效面先修复；None 只表示确无面积）。"""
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


def _valid_geom(geom):
    """任意几何修复为有效形（裁切口径用）。

    无效面（洞在壳外等）必须 make_valid 后再进差分/并集，
    否则 TopologyException 使整段裁切被跳过、边线墨整段
    留在铺装平面内（闭口端点残余）。修复失败返回 None，
    调用方按无裁切形处理并由守关账暴露，不得原样返回
    无效形让下游再抛。"""
    if geom is None or geom.is_empty:
        return geom
    if geom.is_valid:
        return geom
    parts = _valid_parts(geom)
    return _union(parts) if parts else None


def _canopy_geom(item):
    if isinstance(item, (tuple, list)) and len(item) >= 2:
        return item[1]
    return item


def visible_paved(areas, canopy=()):
    """终局可见铺装系统。返回 dict：
    plane_u（铺装身份并集）、cover_u（非铺装可见覆盖）、
    plane_vis（可见铺装＝plane_u − cover_u，融合裁切
    的唯一口径）、stats（面数/面积账）。
    areas/canopy 为 (kind, geom) 表；任一并集为空时对应
    值为 None，调用方按「无平面」直通（不裁切）并公告。
    """
    paved = [p for k, p in (areas or ())
             if k in PAVED_KINDS and p is not None
             and not p.is_empty]
    plane_u = _union(paved)
    cover = [p for k, p in (areas or ())
             if k not in COVER_EXEMPT_KINDS
             and p is not None and not p.is_empty]
    for item in canopy or ():
        g = _canopy_geom(item)
        if g is not None and not g.is_empty:
            cover.append(g)
    cover_u = _union(cover)
    plane_vis = plane_u
    if plane_u is not None and cover_u is not None:
        try:
            _cv = _valid_geom(cover_u)
            plane_vis = plane_u.difference(_cv) if _cv is not None \
                else plane_u
            if plane_vis.is_empty:
                plane_vis = None
        except Exception:
            plane_vis = plane_u
    stats = {
        "paved_faces": len(paved),
        "paved_area_m2": round(float(plane_u.area), 1)
        if plane_u is not None else 0.0,
        "visible_area_m2": round(float(plane_vis.area), 1)
        if plane_vis is not None else 0.0,
        "small_faces": sum(1 for p in paved if p.area < 400.0),
    }
    return {"plane_u": plane_u, "cover_u": cover_u,
            "plane_vis": plane_vis, "stats": stats}


def line_parts(geom):
    """任意几何 → LineString 部件表（≥2 点）。"""
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom] if len(geom.coords) >= 2 else []
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(line_parts(g))
    return out


def split_coords_outside(coords, clip_u):
    """中心线按 clip_u 切分 → 面外段坐标表。
    clip_u 为可见铺装时：面内段删除（平面承载）、衬底
    覆盖段因 plane_vis 已扣覆盖而保留、路口在平面边
    界开口。clip_u 为 None 时原样返回。"""
    cs = [tuple(c) for c in coords]
    if clip_u is None or len(cs) < 2:
        return [cs] if len(cs) >= 2 else []
    clip_v = _valid_geom(clip_u)
    if clip_v is None or clip_v.is_empty:
        return [cs]
    try:
        rest = LineString(cs).difference(clip_v)
    except Exception:
        try:
            from shapely import set_precision
            rest = set_precision(LineString(cs), 0.001).difference(
                set_precision(clip_v, 0.001))
        except Exception:
            # Last resort: subdivide and keep only sub-segments
            # whose midpoint is outside the plane.  Returning the
            # whole line would leave ink + closed mouths deep
            # inside the platform (the fusion residual itself).
            out, cur = [], [cs[0]]
            for a, b in zip(cs, cs[1:]):
                n = max(1, int(LineString([a, b]).length / 0.5) + 1)
                for t in range(n):
                    p0 = (a[0] + (b[0] - a[0]) * t / n,
                          a[1] + (b[1] - a[1]) * t / n)
                    p1 = (a[0] + (b[0] - a[0]) * (t + 1) / n,
                          a[1] + (b[1] - a[1]) * (t + 1) / n)
                    mid = Point((p0[0] + p1[0]) / 2,
                                (p0[1] + p1[1]) / 2)
                    if clip_v.covers(mid):
                        if len(cur) >= 2:
                            out.append(cur)
                        cur = [p1]
                    else:
                        if not cur or cur[-1] != p0:
                            cur = [p0]
                        cur.append(p1)
            if len(cur) >= 2:
                out.append(cur)
            return out
    return [list(g.coords) for g in line_parts(rest)]


def clip_surface(geom, clip_u):
    """带套边/填充并集对可见铺装差分（全局融合裁切，
    旧 QE 山顶窗 _fus_clip 的通用化）。"""
    if geom is None or geom.is_empty or clip_u is None:
        return geom
    g2, c2 = _valid_geom(geom), _valid_geom(clip_u)
    if g2 is None:
        return geom
    if c2 is None or c2.is_empty:
        return g2
    try:
        return g2.difference(c2)
    except Exception:
        from shapely import set_precision
        return set_precision(g2, 0.001).difference(
            set_precision(c2, 0.001))


def offset_edge_lines(coords, dist_m):
    """505 双边线偏移线（中心线两侧 dist_m）。"""
    cs = [tuple(c) for c in coords]
    if len(cs) < 2 or dist_m <= 0:
        return []
    try:
        ls = LineString(cs)
        out = []
        for side in (1, -1):
            out.extend(line_parts(ls.offset_curve(side * dist_m)))
        return out
    except Exception:
        return []


def clip_505_edges(specs, surf_polys, plane_clip_u):
    """505 边线融合裁切。

    specs：[{coords, dist_m, own_idx, exempt_plane, tag}]
      own_idx 是本段带面在 surf_polys 中的下标（自家带
      面不裁自家边线——边线本就在自家带面外缘）；无自
      家面时 None。exempt_plane＝路廊身份豁免（不吃平
      面裁切，他段带面裁切照常——交口内腔仍清）。
    surf_polys：全部带段填充面表（他段表面）。
    plane_clip_u：可见铺装（已扣路廊表面者由调用方定）。
    返回 (results, stats)：results 与 specs 同序，每项
    {tag, lines:[LineString]}；stats 记裁切前后长度。
    邻居并集按 (own_idx, 邻居集, 豁免) 缓存——同路多
    段共享邻居集时不重算。
    """
    tree = None
    if surf_polys:
        try:
            from shapely import STRtree
            tree = STRtree(surf_polys)
        except Exception:
            tree = None
    cache = {}
    results = []
    before = after = 0.0
    for spec in specs:
        lines_out = []
        for off in offset_edge_lines(spec["coords"],
                                     spec["dist_m"]):
            before += off.length
            clip_u = None
            neigh = ()
            if tree is not None:
                try:
                    neigh = tuple(sorted(
                        int(j) for j in tree.query(
                            off, predicate="intersects")
                        if int(j) != spec.get("own_idx")))
                except Exception:
                    neigh = ()
            key = (spec.get("own_idx"), neigh,
                   bool(spec.get("exempt_plane")))
            if key in cache:
                clip_u = cache[key]
            else:
                parts = [surf_polys[j] for j in neigh]
                if plane_clip_u is not None \
                        and not spec.get("exempt_plane"):
                    parts.append(plane_clip_u)
                clip_u = _union(parts)
                cache[key] = clip_u
            if clip_u is None:
                lines_out.append(off)
                after += off.length
                continue
            _cv = _valid_geom(clip_u)
            if _cv is None or _cv.is_empty:
                rest = off
            else:
                try:
                    rest = off.difference(_cv)
                except Exception:
                    from shapely import set_precision
                    rest = set_precision(off, 0.001).difference(
                        set_precision(_cv, 0.001))
            for g in line_parts(rest):
                lines_out.append(g)
                after += g.length
        results.append({"tag": spec.get("tag"),
                        "lines": lines_out})
    stats = {"edge_before_m": round(before, 1),
             "edge_after_m": round(after, 1),
             "edge_removed_m": round(before - after, 1)}
    return results, stats


def merged_components(polys):
    """多边形表 → 并合连通分量表（.omap 铺装对象口径：
    相接面成一个对象，内部接缝不落墨）。"""
    u = _union(polys)
    if u is None:
        return []
    if u.geom_type == "Polygon":
        return [u]
    return [g for g in getattr(u, "geoms", [])
            if g.geom_type == "Polygon" and not g.is_empty]


def seam_length(polys):
    """对象表内部接缝总长：两两边界交线长（>0.5 m 对
    计入，与诊断 quantify.py 同口径）。并合分量之间
    只可能点触，结果应为 0；停车岛等豁免对象由调用
    方单独传入/单列，不混入本账。"""
    ps = [p for p in polys if p is not None and not p.is_empty]
    if len(ps) < 2:
        return 0.0
    tree = None
    try:
        from shapely import STRtree
        tree = STRtree(ps)
    except Exception:
        tree = None
    total = 0.0
    for i, p in enumerate(ps):
        cand = range(i + 1, len(ps))
        if tree is not None:
            try:
                cand = [int(j) for j in tree.query(
                    p, predicate="intersects") if int(j) > i]
            except Exception:
                cand = range(i + 1, len(ps))
        for j in cand:
            try:
                inter = p.boundary.intersection(ps[j].boundary)
                ln = float(inter.length)
            except Exception:
                ln = 0.0
            if ln > 0.5:
                total += ln
    return round(total, 1)


def _deep_part(lines, surf_u):
    """lines 中深入 surf_u 超过 DEEP_M 的总长。"""
    if surf_u is None or not lines:
        return 0.0
    try:
        deep = _valid_geom(surf_u).buffer(-DEEP_M)
    except Exception:
        return 0.0
    if deep.is_empty:
        return 0.0
    total = 0.0
    for g in lines:
        try:
            if g.intersects(deep):
                total += float(g.intersection(deep).length)
        except Exception:
            continue
    return round(total, 1)


def audit_ink(ink_lines, plane_vis, band_surf_u=None,
              platform_edge_coords=(), exported_paved=(),
              exempt_ink_m=0.0, junction_lines=None):
    """融合守关账（纯计算，公告由调用方发）。

    ink_lines：终局非豁免边线墨 LineString 表（裁切后
    505 边线＋切分后线符号段）。band_surf_u 必须是带
    填充面并集（可见路面），不得传套边 case 并集——
    case 是黑边墨自身的占位，505 边线在交口喉部停在
    他路填充界外、case 界内是合法收边，量进内腔账
    即把收边读成残墨（定义订正，门阈值不变）。
    platform_edge_coords：
    501.1 身份通道坐标表（豁免单列）。exported_paved：
    .omap 将导出的铺装对象多边形表（接缝账）。
    """
    ink = [g for g in (ink_lines or [])
           if g is not None and not g.is_empty]
    deep_m = _deep_part(ink, plane_vis)
    # 交口内腔账只量 505 边线：线符号横穿带路是路口
    # 本体（小径过街），不算内腔残墨。
    jink = ink if junction_lines is None else [
        g for g in junction_lines
        if g is not None and not g.is_empty]
    junction_m = _deep_part(jink, band_surf_u)
    mouth_n = 0
    if plane_vis is not None and ink:
        try:
            deep = _valid_geom(plane_vis).buffer(-DEEP_M)
            if not deep.is_empty:
                for g in ink:
                    cs = list(g.coords)
                    for pt in (cs[0], cs[-1]):
                        if deep.covers(Point(pt)):
                            mouth_n += 1
        except Exception:
            mouth_n = 0
    plat_lines = []
    for cs in platform_edge_coords or ():
        if cs is not None and len(cs) >= 2:
            try:
                plat_lines.append(
                    LineString([tuple(c) for c in cs]))
            except Exception:
                continue
    plat_deep_m = _deep_part(plat_lines, plane_vis)
    seam_m = seam_length(list(exported_paved or ()))
    alarm = (deep_m > DEEP_INK_WARN_M
             or junction_m > JUNCTION_INK_WARN_M
             or seam_m > SEAM_WARN_M
             or mouth_n > MOUTH_WARN_N)
    return {
        "deep_ink_m": deep_m,
        "junction_ink_m": junction_m,
        "seam_m": seam_m,
        "mouth_closed_n": mouth_n,
        "platform_deep_exempt_m": plat_deep_m,
        "exempt_ink_m": round(float(exempt_ink_m), 1),
        "alarm": bool(alarm),
    }


def guard_lines(stats, visible_stats=None, edge_stats=None):
    """守关公告行（日志用；每轮必发，超限带 ⚠）。"""
    head = "  融合守关："
    if visible_stats:
        head += (
            f"可见铺装 {visible_stats['visible_area_m2']:.0f} m²"
            f"（身份面 {visible_stats['paved_faces']} 个、"
            f"<400 m² {visible_stats['small_faces']} 个同法吸收）")
    if edge_stats:
        head += (f"；505 边线裁切 "
                 f"{edge_stats['edge_before_m']:.0f}→"
                 f"{edge_stats['edge_after_m']:.0f} m"
                 f"（去内腔/入口墨 "
                 f"{edge_stats['edge_removed_m']:.0f} m）")
    lines = [head]
    lines.append(
        f"    深置墨 {stats['deep_ink_m']:.1f} m"
        f"（门 ≤{DEEP_INK_WARN_M:.0f}）·交口内腔墨 "
        f"{stats['junction_ink_m']:.1f} m"
        f"（门 ≤{JUNCTION_INK_WARN_M:.0f}）·omap 接缝 "
        f"{stats['seam_m']:.1f} m（门 ≤{SEAM_WARN_M}）"
        f"·闭口端点 {stats['mouth_closed_n']}"
        f"（门 {MOUTH_WARN_N}）·豁免墨 "
        f"{stats['exempt_ink_m']:.0f} m（路廊）"
        f"·501.1 深置 {stats['platform_deep_exempt_m']:.0f} m"
        "（身份通道豁免、审计单列）")
    if stats["alarm"]:
        lines.append(
            "    ⚠ 融合守关超限——边线墨仍深入铺装平面/"
            "交口内腔或接缝未清，须查身份豁免标与裁切"
            "链，不得静默交付（v6.66 item7）")
    return lines
