#!/usr/bin/env python3
"""单遍管线重构 v0.1（2026-12-29，用户下令「彻底改掉」）。

旧流程：边生成边差分，每层机制重复切，QE 全图 4691s，
final_face_ops 占 70%，且制造覆盖错误（黄斑等）。

新流程（GSIS 顺序）：
  1. 身份层先行：OSM organize 给身份候选面（草坪/林地/铺装/
     橄榄/建筑/水体…），正射/冠层只在身份区内补充；
  2. 分级只在林地身份区内做（HRDEM CHM 结构分级），
     不跨区生成面；结构推断的 405 一律 provisional 淡蓝，
     confirmed405 需实勘证据，本管线不产生；
  3. 优先级一次排定（building>water>olive>road>vegetation>
     pending>base，同旧 LAYER_CLAIM_RANK），每 kind 先 union
     一次、再对累计已认领并集差分一次——全图只切一遍；
  4. 绘制复用旧 draw_map（符号/版式不变），run.json 记录
     分段计时与五账最小口径。

保留裁定：淡蓝待定、provisional405 淡蓝、520 橄榄、
城市道路铺装（organize 内）、版本标注、未知 kind 具名。
"""
import argparse, csv, json, math, os, sys, time
from collections import defaultdict

TREE = os.path.expanduser(
    "~/workspace/proactivity/batch-all-2026-12-29/tree")
sys.path.insert(0, TREE)
os.chdir(TREE)

import orienteering_map as om
from shapely.geometry import box
from shapely.ops import unary_union
from shapely import make_valid

VERSION = "single-pass v0.8.4 unk-cross-evidence (2026-12-30)"
FOOTER_VERSION = "single-pass v0.8.4"

# 优先级：数值大先认领（同旧 ground_identity LAYER_CLAIM_RANK
# + _KIND_SUBPRIORITY，展平为 kind 全序）
PRIORITY = [
    "roof", "storage_tank",                      # building 层
    "water", "marsh",                            # water
    "garden", "flowerbed", "bed_lav",            # olive 520
    "paved", "paved_trees", "track",             # road
    "planting_bed", "residential", "island",
    "veg_fight", "veg_blocked", "under_fight",
    "veg_walk", "under_slow", "veg_slow",
    "forest", "green_ground", "orchard",
    "open_trees",                                # vegetation
    "forest_provisional", "veg_pending", "forest_unknown",
    "garden_unconfirmed", "residential_pending",                        # pending 淡蓝
    "open", "park", "pitch_grass", "sand",
    "bare_rock", "scree", "construction",
    "campus",                                    # base
]
RANK = {k: len(PRIORITY) - i for i, k in enumerate(PRIORITY)}
TRUE_GREEN = ("veg_slow", "veg_walk", "veg_fight",
              "veg_blocked", "under_slow", "under_fight")
UNRESOLVED = ("veg_pending", "forest_provisional",
              "garden_unconfirmed", "green_ground", "pitch_grass",
              "residential_pending")
WHITE_KINDS = ("campus", "construction", "storage_tank",
               "planting_bed")
# 自下往上认领层（数值大先认领）：地面身份 → 低/中层证据绿
# → 冠层待定/暂定 → 容器底。冠层最后，只在未认领区生成，
# 不盖地面颜色（用户 2026-12-30 裁定）。
LAYER_GROUND = 300
LAYER_EVIDENCE_GREEN = 200
LAYER_CANOPY = 100
LAYER_BASE = 0
GROUND_KINDS = ("roof", "storage_tank", "water", "marsh",
                "garden", "flowerbed", "bed_lav", "paved",
                "paved_trees", "track", "open", "pitch_grass",
                "sand", "bare_rock", "scree", "planting_bed",
                "island", "construction")
GREEN_KINDS = TRUE_GREEN
# 低带份额阶梯（lidar_lowband 冻结值）：<0.028 为 405 区，
# 绿面无低层证据；0.028-0.045 只支撑 406；>=0.045 支撑 408。
LB_406_MIN = 0.028
LB_408_MIN = 0.045


def fake_bed_reflux_decision(in_campus, hard_share):
    """假床回流判据：campus容器内栽植床且带体硬地份额<50%。"""
    return bool(in_campus and hard_share is not None and hard_share < 0.5)

def guard410_decision(share_c3, has_c3):
    """410守卫：无c3不生效(具名)；c3须有限且在[0,1]，
    >=0.10保留410，否则（含NaN/Inf/越界/None）封顶408。"""
    if not has_c3:
        return "not_applied_no_c3"
    if share_c3 is None:
        return "cap408"
    try:
        v = float(share_c3)
    except (TypeError, ValueError):
        return "cap408"
    if not math.isfinite(v) or not (0.0 <= v <= 1.0) or v < 0.10:
        return "cap408"
    return "keep410"

# 正射有效覆盖率下限（未标定，具名）：低于此面内份额不可信，
# 身份进 pending 不放行也不否认。阈值 0.30/0.20 不变。
ORTHO_COVERAGE_MIN = 0.5
# GPT Patch1: UNK 是缺失证据不是零。未知份额上限 0.20
# （GPT 补丁模块值，未实地标定具名）；超限/缺失进
# identity_pending，0.30/0.20 阈值不变，不归一化放大。
ORTHO_UNKNOWN_MAX = 0.20

def _share_ok(v):
    return v is not None and isinstance(v, (int, float)) \
        and math.isfinite(float(v)) and 0.0 <= float(v) <= 1.0

def missing_evidence_bounds(veg_share, paved_share,
                            ortho_coverage, unknown_share,
                            cross=None):
    """v0.8.4 缺失证据上下界（共同分母=候选面积）。
    V/P 为已证份额，M 为全部未知（UNK+未覆盖，不重复计）；
    cross 为别的数据消解量（份额口径，见 cross_resolve_unk）：
    resolved_veg/resolved_paved 把 M 中已消解部分移入已证，
    消解量不得超过 M，超出部分截断并具名。返回上下界。"""
    cov = float(ortho_coverage)
    v = float(veg_share) * cov
    p = float(paved_share) * cov
    m = float(unknown_share) * cov + (1.0 - cov)
    rv = rp = 0.0
    if cross:
        rv = max(0.0, float(cross.get("resolved_veg_share") or 0.0))
        rp = max(0.0, float(cross.get("resolved_paved_share") or 0.0))
        tot = rv + rp
        if tot > m and tot > 0:  # 消解不得超过未知总量
            rv, rp = rv * m / tot, rp * m / tot
        v += rv; p += rp; m -= (rv + rp)
    return {"veg_min": v, "veg_max": v + m,
            "paved_min": p, "paved_max": p + m,
            "missing_share": m,
            "resolved_veg_share": rv, "resolved_paved_share": rp}

def internal_veg_decision(veg_share, paved_share, has_ortho=True,
                          ortho_coverage=None, unknown_share=None,
                          cross=None):
    """面内证据三态。v0.8.4：UNK 不再一刀切 pending——
    先用别的数据（LiDAR/官方层/OSM）消解未知，再以缺失
    上下界判：Vmin>=0.30 且 Pmax<=0.20 才确认绿地；
    Vmax<0.30 或 Pmin>0.20 才拒绝；其余 pending。
    无交叉证据时等价于更严的保守门（UNK 全计入 M）。
    阈值 0.30/0.20 不变，不归一化放大。"""
    if not has_ortho or not _share_ok(veg_share) \
            or not _share_ok(paved_share):
        return {"decision": "identity_pending",
                "reason": "incomplete_ortho_evidence"}
    if not _share_ok(ortho_coverage) \
            or ortho_coverage < ORTHO_COVERAGE_MIN:
        return {"decision": "identity_pending",
                "reason": "ortho_coverage_missing_or_below_min"}
    if not _share_ok(unknown_share):
        return {"decision": "identity_pending",
                "reason": "ortho_unknown_missing"}
    b = missing_evidence_bounds(veg_share, paved_share,
                                ortho_coverage, unknown_share,
                                cross)
    out = {"bounds": {k: round(v, 4) for k, v in b.items()}}
    # 份额一致性：合计越界不得确认（V26）；但 Pmin 已超限
    # 的拒绝不因不一致改判 pending（V08 硬地冠层）
    if veg_share + paved_share + unknown_share > 1.02 \
            and b["paved_min"] <= 0.20 and b["veg_max"] >= 0.30:
        out.update(decision="identity_pending",
                   reason="ortho_shares_inconsistent")
        return out
    if b["veg_min"] >= 0.30 and b["paved_max"] <= 0.20:
        out.update(decision="green_identity",
                   reason="bounds_pass"
                   + ("+cross_resolved" if cross and
                      (b["resolved_veg_share"]
                       + b["resolved_paved_share"]) > 0 else ""))
        return out
    if b["veg_max"] < 0.30 or b["paved_min"] > 0.20:
        out.update(decision="reject", reason="bounds_reject")
        return out
    out.update(decision="identity_pending",
               reason="missing_evidence_bounds_undecided")
    return out

def cross_resolve_unk(comp_area_m2, unknown_share, coverage,
                      lidar_lb_share=None, lidar_has_data=False,
                      official_soft_share=None,
                      official_planting_share=None,
                      osm_green_share=None, osm_hard_share=None):
    """v0.8.4 UNK 交叉消解：未知格子用别的数据定性。
    每源给出可消解的未知份额上限（候选面积口径），多源
    取并集近似（max 而非 sum，防重复计同一未知区）：
    - 官方 soft landscape（管理身份独立源，非地面真值）：
      官方绿地覆盖处，未知按绿地消解；栽植床另记。
    - OSM 绿地身份（forest/park/green_ground 等组织面）：
      覆盖处未知按绿地消解；OSM 硬地覆盖处按铺装消解。
    - LiDAR 低带：lb_share>=0.045 有低层植被实存，未知
      按植被消解至多 lb 份额量级（保守取 lb 本身）；
      lb 读到无（<0.028 且有数据）不消解为铺装——
      无低层植被≠铺装（草坪/林下空地皆然）。
    返回 resolved_veg/paved 份额 + 分源计量（m²）。"""
    if not _share_ok(unknown_share) or not _share_ok(coverage):
        return {"resolved_veg_share": 0.0,
                "resolved_paved_share": 0.0, "by_source_m2": {}}
    m = float(unknown_share) * float(coverage) + (1.0 - float(coverage))
    veg_caps, paved_caps, by = {}, {}, {}
    if _share_ok(official_soft_share):
        veg_caps["official_soft"] = min(m, float(official_soft_share))
    if _share_ok(osm_green_share):
        veg_caps["osm_green"] = min(m, float(osm_green_share))
    if lidar_has_data and _share_ok(lidar_lb_share) \
            and float(lidar_lb_share) >= LB_408_MIN:
        veg_caps["lidar_lowband"] = min(m, float(lidar_lb_share))
    if _share_ok(osm_hard_share):
        paved_caps["osm_hard"] = min(m, float(osm_hard_share))
    rv = max(veg_caps.values()) if veg_caps else 0.0
    rp = max(paved_caps.values()) if paved_caps else 0.0
    if rv + rp > m and rv + rp > 0:
        rv, rp = rv * m / (rv + rp), rp * m / (rv + rp)
    for k, v in veg_caps.items():
        by[k] = round(v * comp_area_m2, 1)
    for k, v in paved_caps.items():
        by[k] = round(v * comp_area_m2, 1)
    return {"resolved_veg_share": rv, "resolved_paved_share": rp,
            "by_source_m2": by,
            "official_planting_share": official_planting_share}

def internal_veg_identity(veg_share, paved_share, has_ortho=True,
                          ortho_coverage=None, unknown_share=None):
    return internal_veg_decision(
        veg_share, paved_share, has_ortho,
        ortho_coverage, unknown_share)["decision"] == "green_identity"

def island520_decision(area_m2, ring_paved_share, veg_share,
                       paved_share, water_share=0.0,
                       building_share=0.0, ortho_coverage=None,
                       unknown_share=None, cross=None,
                       restriction_evidence=None):
    """环岛/隔离带520（v0.8.4 独立证据通道）：520 是通行
    限制属性，与绿地身份分开判。
    - restriction_evidence="field_verified"/"verified_source"
      （实勘/可靠独立源确认禁入）：不受 UNK 门否决，
      仍须无水体/建筑冲突（冲突份额缺失/NaN 也不放行）。
    - 仅环带形态+植被证据：自动候选，须面内上下界确认
      绿地才成 520，否则 island_candidate_not_520 待核，
      不自动豁免 UNK。"""
    if area_m2 is None or area_m2 >= 5000:
        return {"decision": "not_island", "reason": "area_ge_5000"}
    if not _share_ok(ring_paved_share) or ring_paved_share < 0.5:
        return {"decision": "not_island", "reason": "ring_paved_lt_0.5"}
    # 冲突份额无效（None/NaN/越界）不得跳过检查（GPT P0-6）
    if not _share_ok(water_share) or not _share_ok(building_share):
        return {"decision": "island_candidate_not_520",
                "reason": "conflict_share_invalid"}
    if water_share > 0.05 or building_share > 0.05:
        return {"decision": "island_candidate_not_520",
                "reason": "water_or_building_conflict"}
    if restriction_evidence in ("field_verified",
                                "verified_source"):
        return {"decision": "island520",
                "reason": "restriction_" + restriction_evidence
                          + "+no_water_building_conflict",
                "access_status": "restricted_confirmed",
                "restriction_evidence": restriction_evidence}
    d = internal_veg_decision(veg_share, paved_share, True,
                              ortho_coverage, unknown_share, cross)
    if d["decision"] != "green_identity":
        return {"decision": "island_candidate_not_520",
                "reason": "internal_evidence_" + d["decision"],
                "access_status": "restricted_candidate",
                "restriction_evidence": "ring_geometry_only"}
    return {"decision": "island520",
            "reason": "ring_paved_isolation_belt+internal_pass"
                      "+no_water_building_conflict",
            "access_status": "restricted_candidate",
            "restriction_evidence": "ring_geometry_only"}


def _union_or_none(geoms):
    gs=[g for g in (geoms or []) if g is not None and not g.is_empty]
    return unary_union(gs) if gs else None

def reconcile_nested_decisions(pass_geoms, pending_geoms,
                               reject_geoms, island_geoms=()):
    """GPT Patch2: 嵌套候选片段决策冲突对账。同一地面被
    green 片段与 pending/reject 片段同时覆盖时，green
    不自动授权整并集：冲突区从 green 扣除、转入 pending
    并具名计量；同决策重叠只记 duplicate 不改判。"""
    g=_union_or_none(pass_geoms); pend=_union_or_none(pending_geoms)
    rej=_union_or_none(reject_geoms); isl=_union_or_none(island_geoms)
    non_green=_union_or_none([x for x in (pend,rej) if x is not None])
    conflict=None
    if g is not None and non_green is not None:
        conflict=g.intersection(non_green)
        if conflict.is_empty: conflict=None
    green_out=g.difference(conflict) if (g is not None and conflict is not None) else g
    if green_out is not None and green_out.is_empty: green_out=None
    # v0.8.4: 520 参加完整冲突对账。island 与 pending/reject
    # 重叠处身份未定，冲突区从 island 扣除转 pending；
    # island 与 green 重叠为同绿地身份的限制属性叠加，
    # 保留 island 并计量（终局 garden 优先），不双计绿。
    isl_conflict=None; isl_green_overlap=0.0
    if isl is not None and non_green is not None:
        isl_conflict=isl.intersection(non_green)
        if isl_conflict.is_empty: isl_conflict=None
    if isl is not None and green_out is not None:
        isl_green_overlap=isl.intersection(green_out).area
    isl_out=isl.difference(isl_conflict) if (isl is not None and isl_conflict is not None) else isl
    if isl_out is not None and isl_out.is_empty: isl_out=None
    if isl_conflict is not None:
        conflict=_union_or_none([x for x in (conflict,isl_conflict) if x is not None])
    pend_out=_union_or_none([x for x in (pend,conflict) if x is not None])
    raw=sum(x.area for x in list(pass_geoms or [])+list(pending_geoms or [])
            +list(reject_geoms or [])+list(island_geoms or []))
    union_all=_union_or_none([x for x in (g,pend,rej,isl) if x is not None])
    return {"green":green_out,"pending":pend_out,"reject":rej,
            "island":isl_out,"conflict":conflict,
            "stats":{"candidate_raw_sum_m2":round(raw,1),
              "candidate_union_m2":round(union_all.area,1) if union_all else 0.0,
              "duplicate_overlap_m2":round(raw-(union_all.area if union_all else 0.0),1),
              "decision_conflict_m2":round(conflict.area,1) if conflict else 0.0,
              "green_before_m2":round(g.area,1) if g else 0.0,
              "green_after_m2":round(green_out.area,1) if green_out else 0.0,
              "pending_before_m2":round(pend.area,1) if pend else 0.0,
              "pending_after_m2":round(pend_out.area,1) if pend_out else 0.0,
              "island_before_m2":round(isl.area,1) if isl else 0.0,
              "island_after_m2":round(isl_out.area,1) if isl_out else 0.0,
              "island_conflict_m2":round(isl_conflict.area,1) if isl_conflict else 0.0,
              "island_green_overlap_m2":round(isl_green_overlap,1),
              "rule":"green/island ∩(pending∪reject)->pending; island∩green=restriction overlay kept; same-decision overlap duplicate only"}}

def signed_ledger_residual(area_m2, claimed_m2, tol_m2=1.0):
    """GPT Patch3: 带符号残差 + overclaim 显式字段。
    禁 max(0,area-claimed) 掩盖超额认领。"""
    uncl=float(area_m2)-float(claimed_m2)
    over=max(0.0,-uncl)
    return {"unclaimed_m2":round(uncl,1),
            "overclaim_m2":round(over,1),
            "ledger_closed":bool(over<=tol_m2),
            "ledger_status":"PASS" if over<=tol_m2 else "FAIL_OVERCLAIM",
            "closure_delta_m2":round(float(claimed_m2)+uncl-float(area_m2),2)}

def independent_ledger(candidate_geom, dest_geoms_by_kind,
                       tol_m2=1.0):
    """v0.8.4 台账独立几何残差：unclaimed 由几何差分独立
    算，claimed_sum 与 claimed_union 分开，overlap=sum-union，
    closure_delta=sum+unclaimed-candidate（非恒等式）。
    dest_geoms_by_kind: kind->[geom]（终局分区片）。"""
    if candidate_geom is None or candidate_geom.is_empty:
        return {"candidate_m2":0.0,"claimed_sum_m2":0.0,
          "claimed_union_m2":0.0,"overlap_m2":0.0,
          "unclaimed_m2":0.0,"overclaim_m2":0.0,
          "closure_delta_m2":0.0,"ledger_closed":True,
          "ledger_status":"PASS_ZERO_CANDIDATE",
          "destination_by_kind_m2":{}}
    by_kind={}; inters=[]
    for k,gs in (dest_geoms_by_kind or {}).items():
        a=0.0
        for g in gs or []:
            if g is None or g.is_empty: continue
            inter=candidate_geom.intersection(g)
            if not inter.is_empty:
                inters.append(inter); a+=inter.area
        if a>0.05: by_kind[k]=round(a,1)
    claimed_sum=sum(g.area for g in inters)
    claimed_union=_union_or_none(
        [make_valid(g) for g in inters])
    cu=claimed_union.area if claimed_union else 0.0
    if claimed_union is None:
        unclaimed=candidate_geom.area
    else:
        try:
            unclaimed=candidate_geom.difference(claimed_union).area
        except Exception:
            from shapely import set_precision as _sp
            unclaimed=_sp(make_valid(candidate_geom),0.001).difference(
                _sp(make_valid(claimed_union),0.001)).area
    overlap=claimed_sum-cu
    delta=claimed_sum+unclaimed-candidate_geom.area
    over=max(0.0,overlap)
    closed=abs(delta)<=max(tol_m2,0.001*candidate_geom.area) \
        and over<=max(tol_m2,0.001*candidate_geom.area)
    return {"candidate_m2":round(candidate_geom.area,1),
      "claimed_sum_m2":round(claimed_sum,1),
      "claimed_union_m2":round(cu,1),
      "overlap_m2":round(overlap,1),
      "unclaimed_m2":round(unclaimed,1),
      "overclaim_m2":round(over,1),
      "closure_delta_m2":round(delta,2),
      "ledger_closed":bool(closed),
      "ledger_status":"PASS" if closed else "FAIL",
      "destination_by_kind_m2":by_kind}

def audit_pending_destinations(candidate, partitioned, tol_m2=1.0):
    """GPT Patch4: pending 候选完整去向闭合。
    candidate_union = kept + lost_ground + lost_other
    + unclaimed；kept 另分 green/paved/structure 明细
    （终局 kind 分组，互斥）。残差带符号，不钳零。"""
    if candidate is None or candidate.is_empty:
        return {"candidate_union_m2":0.0,"kept_m2":0.0,
          "lost_ground_m2":0.0,"lost_other_m2":0.0,
          "unclaimed_m2":0.0,"closure_delta_m2":0.0,
          "kept_split_m2":{"green":0.0,"paved":0.0,"structure":0.0},
          "destination_by_kind_m2":{},"accounting_closure_status":"PASS",
          "identity_preservation_status":"PASS",
          "illegal_transition_m2":0.0,"illegal_by_kind_m2":{},
          "status":"PASS_ZERO_CANDIDATE"}
    by_kind={}
    for k,geom in partitioned or []:
        a=candidate.intersection(geom).area
        if a>0.05: by_kind[k]=round(by_kind.get(k,0.0)+a,1)
    part_u=_union_or_none([g for _k,g in partitioned or []])
    unclaimed=(candidate.difference(part_u).area
               if part_u is not None else candidate.area)
    kept=by_kind.get("veg_pending",0.0)
    ground_kinds=set(GROUND_KINDS)|{"park","open","campus",
        "residential","townhouse_open_base"}
    lost_ground=sum(v for k,v in by_kind.items() if k in ground_kinds)
    lost_other=sum(v for k,v in by_kind.items()
                   if k not in ground_kinds and k!="veg_pending")
    total=kept+lost_ground+lost_other+unclaimed
    delta=total-candidate.area
    split={"green":round(sum(by_kind.get(k,0.0) for k in
              TRUE_GREEN+("forest_provisional","garden",
              "flowerbed","bed_lav","green_ground")),1),
           "paved":round(sum(by_kind.get(k,0.0) for k in
              ("paved","paved_trees","track")),1),
           "structure":round(sum(by_kind.get(k,0.0) for k in
              ("roof","storage_tank","construction")),1)}
    ok=abs(delta)<=max(tol_m2,0.001*candidate.area)
    # v0.8.4 去向合法性：闭合≠合法。pending 终局只许保留
    # veg_pending，或被有独立地面证据的 kind 认领（铺装/
    # 建筑/水体/520 橄榄）；变真绿/暂定405/默认黄白底/
    # 未认领均为非法身份转换，面积>容差即 FAIL。
    _legal_ground={"paved","paved_trees","track","roof",
        "storage_tank","water","marsh","garden","flowerbed",
        "bed_lav","island","planting_bed","construction","open"}
    _illegal={k:v for k,v in by_kind.items()
              if k!="veg_pending" and k not in _legal_ground}
    _illegal_m2=sum(_illegal.values())+unclaimed
    _legal_ok=_illegal_m2<=max(tol_m2,0.001*candidate.area)
    return {"candidate_union_m2":round(candidate.area,1),
      "kept_m2":round(kept,1),
      "lost_ground_m2":round(lost_ground,1),
      "lost_other_m2":round(lost_other,1),
      "unclaimed_m2":round(unclaimed,1),
      "closure_delta_m2":round(delta,2),
      "kept_split_m2":split,
      "destination_by_kind_m2":by_kind,
      "accounting_closure_status":"PASS" if ok else "FAIL",
      "identity_preservation_status":"PASS" if _legal_ok else "FAIL",
      "illegal_transition_m2":round(_illegal_m2,1),
      "illegal_by_kind_m2":_illegal,
      "status":"PASS" if (ok and _legal_ok) else "FAIL",
      "rule":"candidate_union=kept+lost_ground+lost_other+unclaimed; pending终局只许veg_pending或独立地面证据kind,变真绿/默认底/未认领=非法转换"}

def render_overpaint_alarm(masks):
    """渲染层覆盖报警（合成/栅格掩膜）：淡蓝不得盖绿、
    绿不得盖地面、520不得被淡蓝/绿盖。masks: name->set。"""
    alarms = {}
    pairs = [("paleblue_over_green", "paleblue", "green"),
             ("green_over_ground", "green", "ground"),
             ("paleblue_over_olive520", "paleblue", "olive520"),
             ("green_over_olive520", "green", "olive520")]
    for name, top, under in pairs:
        alarms[name] = len(masks.get(top, set())
                           & masks.get(under, set()))
    alarms["alarm"] = any(v > 0 for k, v in alarms.items())
    return alarms

def layer_of(kind):
    if kind in GROUND_KINDS:
        return LAYER_GROUND
    if kind in GREEN_KINDS:
        return LAYER_EVIDENCE_GREEN
    if kind in ("forest_provisional", "veg_pending",
                "garden_unconfirmed", "green_ground", "orchard"):
        return LAYER_CANOPY
    return LAYER_BASE  # park/campus 容器底


def _polys(geom):
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return list(geom.geoms)
    return [g for g in getattr(geom, "geoms", [])
            if g.geom_type == "Polygon"]


_face_seq = [0]
def mkface(kind, geom, layer, source, evidence="",
           ground_identity=None, identity_status=None,
           runnability_status=None):
    _face_seq[0] += 1
    if ground_identity is None:
        ground_identity = ("green" if kind in GREEN_KINDS else
                           "olive520" if kind in
                           ("garden", "flowerbed", "bed_lav",
                            "residential", "island") else
                           "pending" if kind in UNRESOLVED else kind)
    if identity_status is None:
        identity_status = ("pending" if kind in UNRESOLVED
                           else "confirmed")
    if runnability_status is None:
        runnability_status = ("graded" if kind in GREEN_KINDS else
                              "pending" if kind in
                              ("veg_pending",
                               "forest_provisional") else "n/a")
    return {"face_id": f"f{_face_seq[0]:05d}", "kind": kind,
            "geom": geom, "layer": layer, "source": source,
            "evidence": evidence,
            "ground_identity": ground_identity,
            "identity_status": identity_status,
            "runnability_status": runnability_status}

def single_pass_partition(faces, frame):
    """faces: [dict face_id/kind/geom/layer/source/evidence]。
    逐面按层级+kind序认领；切分碎片继承父 face_id 与证据
    （最小证据继承，无不可变账）。返回 (partitioned, stats)，
    stats 含 kind_claim_matrix：候选 kind 面积被先认领 kind
    吃掉多少。"""
    unknown = set()
    claimed = None
    claimed_by_kind = {}
    out = []
    stats = {"kind_area_m2": {}, "sliver_dropped_m2": 0.0,
             "candidate_raw_sum_m2": 0.0,
             "sliver_dropped_n": 0, "unknown_kinds": [],
             "kind_claim_matrix_m2": {},
             "face_ledger": []}
    ordered = sorted(faces, key=lambda f: -(RANK.get(f["kind"], 0) + f["layer"]))
    for f in ordered:
        kind, geom = f["kind"], f["geom"]
        if geom is None or geom.is_empty:
            continue
        if kind not in RANK:
            unknown.add(kind)
        u = unary_union(_polys(make_valid(geom))).intersection(frame)  # 溶解自重叠环，防area双计
        cand_area = u.area
        stats["candidate_raw_sum_m2"] += cand_area
        lost = {}
        if claimed is not None and not claimed.is_empty:
            if kind in GREEN_KINDS + ("veg_pending",
                                      "forest_provisional"):
                try:
                    inter = u.intersection(claimed)
                except Exception:
                    inter = make_valid(u).intersection(make_valid(claimed))
                if inter.area > 0.01:
                    for ck, cg in claimed_by_kind.items():
                        try:
                            a = inter.intersection(cg).area
                        except Exception:
                            try:
                                a = make_valid(inter).intersection(make_valid(cg)).area
                            except Exception:
                                a = 0.0
                        if a > 0.01:
                            lost[ck] = round(a, 1)
            try:
                u = u.difference(claimed)
            except Exception:
                u = make_valid(u).difference(make_valid(claimed))
        kept = []
        _kept_u = None
        for poly in _polys(unary_union(_polys(u))):  # 终局片溶解
            if _kept_u is not None:
                poly = poly.difference(_kept_u)
                for _sub in _polys(poly):
                    if _sub.area >= 1.0:
                        kept.append(_sub); out.append((kind, _sub))
                        _kept_u = unary_union([_kept_u, _sub])
                    else:
                        stats["sliver_dropped_m2"] += _sub.area
                        stats["sliver_dropped_n"] += 1
                continue
            if poly.area < 1.0:
                stats["sliver_dropped_m2"] += poly.area
                stats["sliver_dropped_n"] += 1
            else:
                kept.append(poly)
                out.append((kind, poly))
                _kept_u = poly if _kept_u is None else unary_union([_kept_u, poly])
        kept_area = sum(poly.area for poly in kept)
        stats["kind_area_m2"][kind] = round(
            stats["kind_area_m2"].get(kind, 0.0) + kept_area, 1)
        for ck, a in lost.items():
            row = stats["kind_claim_matrix_m2"].setdefault(kind, {})
            row[ck] = round(row.get(ck, 0.0) + a, 1)
        stats["face_ledger"].append({
            "face_id": f["face_id"], "kind": kind,
            "source": f["source"], "evidence": f["evidence"],
            "ground_identity": f.get("ground_identity"),
            "identity_status": f.get("identity_status"),
            "runnability_status": f.get("runnability_status"),
            "candidate_m2": round(cand_area, 1),
            "kept_m2": round(kept_area, 1),
            "pieces": len(kept), "lost_to": lost})
        if kept:
            ku = unary_union(kept)
            claimed = ku if claimed is None else unary_union([claimed, ku])
            prev = claimed_by_kind.get(kind)
            claimed_by_kind[kind] = ku if prev is None else unary_union([prev, ku])
    # 终局互斥修复遍：单对 veg_pending 实测重叠 201㎡
    # （claimed 差分精度失效），逐片对累计并集再差分保证互斥
    _acc = None; _fixed = []; _repair_removed = 0.0; _repair_sliver = 0.0
    for _k, _p in out:
        if _acc is not None:
            _before = _p.area
            _p = _p.difference(_acc)
            _repair_removed += max(0.0, _before - _p.area)
        for _sub in _polys(unary_union(_polys(_p))):
            if _sub.area >= 1.0:
                _fixed.append((_k, _sub))
                _acc = _sub if _acc is None else unary_union([_acc, _sub])
            else:
                _repair_sliver += _sub.area
    out = _fixed
    stats["overlap_repair_removed_m2"] = round(_repair_removed, 3)
    stats["overlap_repair_sliver_m2"] = round(_repair_sliver, 3)
    stats["kind_area_m2"] = {}
    for _k, _p in out:
        stats["kind_area_m2"][_k] = round(
            stats["kind_area_m2"].get(_k, 0.0) + _p.area, 1)
    stats["unknown_kinds"] = sorted(unknown)
    # P1：claimed 以终局几何重算；初始认领/碎片/修复分开记
    # v0.8.2: initial 是认领并集非候选总和，改名具名；
    # overlap 用未舍入值相减再舍入，杜绝 -0.017 类负重叠。
    stats["initial_claimed_union_area_m2"] = round(
        claimed.area if claimed else 0.0, 1)
    _final_sum = sum(p.area for _k, p in out)
    stats["final_claimed_area_m2"] = round(_final_sum, 1)
    stats["claimed_area_m2"] = stats["final_claimed_area_m2"]
    stats["candidate_raw_sum_m2"] = round(
        stats["candidate_raw_sum_m2"], 1)
    _cand_union = unary_union([p for _k, p in out]).area if out else 0.0
    stats["final_geometry_overlap_m2"] = round(
        _final_sum - _cand_union, 3) + 0.0  # -0.0 显示归正, raw 另记
    stats["final_geometry_overlap_raw_m2"] = _final_sum - _cand_union
    return out, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--name", default="Map")
    ap.add_argument("--extent-w", type=float, default=1100)
    ap.add_argument("--extent-h", type=float, default=860)
    ap.add_argument("--scale", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--declination", type=float, default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--diagnose-v02", action="store_true",
                    help="旧认领规则纯诊断（住宅认领/旧正射区）")
    ap.add_argument("--items", default="1,2,3,4,5,6,7",
                    help="启用的细节件号逗号表（每件单独开关）")
    ap.add_argument("--footer-version", default=FOOTER_VERSION,
                    help="图面页脚版本字样（参数化，不写死旧版）")
    ap.add_argument("--extra-mode", default="green_first",
                    choices=["none","cover06","cover06_verified","green_first"],
                    help="0.6扩区对照: none基线/cover06/cover06+独立身份核验")
    ap.add_argument("--skip-draw", action="store_true",
                    help="对照实验只出run.json/partition，不绘制")
    args = ap.parse_args()
    ITEMS = {int(x) for x in args.items.split(",") if x.strip()}
    detail_stats = {"items_enabled": sorted(ITEMS)}
    args.out = os.path.abspath(args.out)
    os.makedirs(args.out, exist_ok=True)
    t0 = time.time()
    marks = {}

    def mark(name):
        marks[name] = round(time.time() - t0, 1)
        print(f"[{marks[name]:7.1f}s] {name}", flush=True)

    half_w, half_h = args.extent_w / 2, args.extent_h / 2
    frame = box(-half_w, -half_h, half_w, half_h)
    frame_area = frame.area
    # 件4：偏角钉死（缺省钉 QE 验收值，不随日期漂移）+
    # 520 kind 集合单定义（ground_identity.OLIVE_520_KINDS_SPRINT）
    PINNED_DECL = 15.331980524977771
    if 4 in ITEMS:
        decl = args.declination if args.declination is not None else PINNED_DECL
        from ground_identity import OLIVE_520_KINDS_SPRINT as OLIVE520
        import kind_sets as _ks
        detail_stats["item4"] = {"declination_pinned": decl,
            "olive520_kinds": list(OLIVE520),
            "true_hard": list(_ks.TRUE_HARD_KINDS),
            "belt_hard": list(_ks.BELT_HARD_KINDS),
            "containers": list(_ks.CONTAINER_KINDS)}
    else:
        decl = args.declination or 0.0
        OLIVE520 = ("garden", "flowerbed", "bed_lav")
    proj = om.Projector(args.lat, args.lon, decl_deg=decl)

    # ---- 1. 身份候选（OSM organize，一次） ----
    s_lat, w_lon, n_lat, e_lon = om._frame_bbox(proj, half_w, half_h)
    snap = os.environ.get("ORIMAP_OSM_SNAPSHOT")
    if snap:
        elements = json.load(open(snap))
        print(f"OSM 冻结快照 {snap}: {len(elements)} 要素")
    else:
        elements = om.fetch_osm(s_lat, w_lon, n_lat, e_lon)
        print(f"OSM 实时: {len(elements)} 要素")
    (areas, buildings, roads, waters_line, barriers, feature_pts,
     points, railways, powerlines, cliffs, bridges, peaks,
     oob, aerialways, org_meta) = om.organize(
        elements, proj, half_w, half_h)
    mark("identity_candidates_organize")
    # ---- 道路身份/符号计划（v0.4 修：v0.3 原始线直送
    # draw_map 回退口径，全路 505/宽 3m，城市路不是 501）----
    import generalisation as _gen_roads
    from shapely.geometry import LineString as _LS
    def _road_len(rr):
        return sum(_LS(cs).length for _h, cs in rr if len(cs) >= 2)
    road_diag = {"raw_n": len(roads), "raw_len_m": round(_road_len(roads),1),
                 "raw_by_hw_len_m": {}}
    for _h, _cs in roads:
        if len(_cs) >= 2:
            road_diag["raw_by_hw_len_m"][_h] = round(
                road_diag["raw_by_hw_len_m"].get(_h, 0.0) + _LS(_cs).length, 1)
    # 语境标记（旧主线同口径最小移植）：林地/近建筑/建成
    # 开敞/公园陆域。缺标记时公园步道全吃城市默认 501。
    _wood=[p for k,p in areas if k in ("forest","forest_unknown")]
    _wood_buf=unary_union(_wood).buffer(15.0) if _wood else None
    _open_parts=[p for k,p in areas if k in ("park","campus","paved","open")]
    _open_u=unary_union(_open_parts) if _open_parts else None
    _bld_u=unary_union(buildings) if buildings else None
    _park_parts=[p for k,p in areas if k=="park"]
    _land_u=None
    if _park_parts:
        from shapely.geometry import Point as _Pt
        _pu=unary_union(_park_parts).buffer(3.0)
        _lparts=list(_pu.geoms) if _pu.geom_type=="MultiPolygon" else [_pu]
        _hit=[q for q in _lparts if q.contains(_Pt(0.0,0.0))]
        _core=_hit[0] if _hit else max(_lparts,key=lambda q:q.area)
        _core_b=_core.buffer(15.0)
        _sel=[_core]+[q for k,q in areas if k in ("forest","forest_unknown","open","garden","paved","campus") and q.intersects(_core_b)]
        _land_u=unary_union(_sel).buffer(8.0)
    _bld15=_bld_u.buffer(15.0) if _bld_u is not None else None
    _bld30=_bld_u.buffer(30.0) if _bld_u is not None else None
    _ctx={"woodland":0,"near_building":0,"campus":0,"park_land":0}
    for (_h,_cs),_m in zip(roads, org_meta["road_meta"]):
        if len(_cs)<2: continue
        _seg=_LS(_cs); _m["seg_len_m"]=float(_seg.length)
        if _wood_buf is not None and _wood_buf.intersects(_seg):
            _m["woodland_ctx"]=True; _ctx["woodland"]+=1
        if _bld_u is not None and _bld15.intersects(_seg):
            _m["near_building"]=True; _ctx["near_building"]+=1
        if not _m.get("woodland_ctx") and ((_open_u is not None and _open_u.intersects(_seg)) or (_bld30 is not None and _bld30.intersects(_seg))):
            _m["campus_ctx"]=True; _ctx["campus"]+=1
        if _land_u is not None and _seg.length>0:
            _frac=_seg.intersection(_land_u).length/_seg.length
            if _frac>=0.6:
                _m["park_land"]=True; _ctx["park_land"]+=1
    road_diag["context_marks"]=_ctx
    roads, org_meta["road_meta"], _prep = _gen_roads.prepare_roads(
        roads, org_meta["road_meta"], areas, "sprint")
    # 正射步道横断面（旧主线 v6.68）：未知表面/宽度 footway
    # 露段确认表面+宽度估算，公园路 1.8m 分流的证据来源。
    _oi_early=None; _tr_n={"transect":0,"surface":0,"width":0}
    try:
        if 5 not in ITEMS:
            raise RuntimeError("件5关：横断面不接（v0.4口径）")
        # 件5：横断面改用随包身份格（OrthoIdentity 1m格，
        # 本地缓存/随包格，不抓 Esri 瓦片、不挂死），见下方
        # ortho_identity 构建后 grid_transect 回填 road_meta。
        raise RuntimeError("件5走身份格横断面（延后至身份格构建后）")
        from ortho_imagery import OrthoImagery as _OImg
        _oi_early=_OImg(proj, half_w, half_h)
        if _oi_early is not None and _oi_early.ok:
            for (_h,_cs),_m in zip(roads, org_meta["road_meta"]):
                if _h not in ("footway","path") or len(_cs)<2: continue
                if _m.get("surface") and _m.get("width"): continue
                _tr=_oi_early.path_transect(_cs)
                if not _tr: continue
                _tr_n["transect"]+=1
                _m["ortho_exposed_frac"]=_tr["exposed_frac"]
                if _tr.get("surface"):
                    _m["ortho_surface"]=_tr["surface"]; _tr_n["surface"]+=1
                if _tr.get("width_m"):
                    _m["ortho_width_m"]=_tr["width_m"]; _tr_n["width"]+=1
    except Exception as _e:
        print(f"正射步道横断面跳过（具名）: {_e}")
    road_diag["ortho_transect"]=_tr_n
    # 件5：身份格横断面（随包/缓存 1m 格采样，不抓瓦片）
    _oi_grid = None
    if 5 in ITEMS:
        try:
            from ortho_identity import OrthoIdentity as _OI
            _oi_grid = _OI(proj, half_w, half_h)
            if _oi_grid.ok:
                import numpy as _np
                from scipy.spatial import cKDTree as _KD
                _pts = _np.stack([_oi_grid.EX.ravel(),
                                  _oi_grid.EY.ravel()], 1)
                _tree = _KD(_pts)
                _cls = _oi_grid.cls.ravel()
                def _grid_transect(coords):
                    from shapely.geometry import LineString as _L
                    line = _L(coords)
                    if line.length < 6.0: return None
                    n = max(3, min(60, int(line.length // 4.0)))
                    widths, exposed, paved_c, soil_c = [], 0, 0, 0
                    for i in range(n):
                        d = (i + 0.5) * line.length / n
                        pt = line.interpolate(d)
                        p2 = line.interpolate(min(line.length, d + 2.0))
                        dx, dy = p2.x - pt.x, p2.y - pt.y
                        L = (dx*dx + dy*dy) ** 0.5 or 1.0
                        nx, ny = -dy / L, dx / L
                        offs = [o * 0.5 for o in range(-6, 7)]
                        q = _np.array([[pt.x + nx*o, pt.y + ny*o]
                                       for o in offs])
                        _dd, _ii = _tree.query(q)
                        prof = [int(_cls[j]) if _dd[k] < 1.5 else 0
                                for k, j in enumerate(_ii)]
                        c = prof[len(prof)//2]
                        if c not in (1, 4):  # 中心非铺装/土面=未露
                            continue
                        exposed += 1
                        if c == 1: paved_c += 1
                        else: soil_c += 1
                        # 中心连续非植被带宽（cls 3/2 为植被）
                        lo = hi = len(prof)//2
                        while lo > 0 and prof[lo-1] not in (2, 3): lo -= 1
                        while hi < len(prof)-1 and prof[hi+1] not in (2, 3): hi += 1
                        widths.append((hi - lo + 1) * 0.5)
                    if not exposed: return None
                    widths.sort()
                    return {"exposed_frac": exposed / n,
                            "surface": "paved" if paved_c >= soil_c else "unpaved",
                            "width_m": widths[len(widths)//2]}
                for (_h, _cs), _m in zip(roads, org_meta["road_meta"]):
                    if _h not in ("footway", "path") or len(_cs) < 2: continue
                    if _m.get("surface") and _m.get("width"): continue
                    _tr = _grid_transect(_cs)
                    if not _tr: continue
                    _tr_n["transect"] += 1
                    _m["ortho_exposed_frac"] = _tr["exposed_frac"]
                    _m["ortho_surface"] = _tr["surface"]; _tr_n["surface"] += 1
                    _m["ortho_width_m"] = _tr["width_m"]; _tr_n["width"] += 1
                road_diag["ortho_transect"] = _tr_n
                detail_stats["item5"] = {"source": "ortho_identity_grid_1m",
                                         **_tr_n}
            else:
                detail_stats["item5"] = {"source": "grid_unavailable",
                                         "status": str(_OI.LAST_STATUS)}
        except Exception as _e:
            print(f"件5身份格横断面跳过（具名）: {_e}")
            detail_stats["item5"] = {"error": str(_e)}
    _records = _gen_roads.build_road_records(org_meta["road_meta"], style="sprint")
    road_plans = _gen_roads.analyse_road_network(
        _records, roads, waters_line, bridges, "sprint", args.scale)
    road_diag["prep"] = _prep
    road_diag["prepared_n"] = len(roads)
    road_diag["prepared_len_m"] = round(_road_len(roads),1)
    _sym_len, _sym_band_area = {}, {}
    for _pl in road_plans:
        _L = sum(_LS(pc).length for pc in (_pl.get("pieces") or []) if len(pc) >= 2)
        _sym_len[_pl.get("symbol")] = round(_sym_len.get(_pl.get("symbol"),0.0)+_L,1)
        _w = _pl.get("width_m") or 0.0
        _sym_band_area[_pl.get("symbol")] = round(
            _sym_band_area.get(_pl.get("symbol"),0.0)+_L*_w,1)
    road_diag["plan_symbol_len_m"] = _sym_len
    road_diag["plan_band_area_m2_len_x_width"] = _sym_band_area
    road_diag["plan_widths_m"] = sorted({round(_pl.get("width_m"),2)
        for _pl in road_plans if _pl.get("width_m")})
    print(f"道路诊断 {road_diag}")
    mark("roads_prepared_plans")

    # ---- 2. 高程 + 冠层分级（只在林地身份区内生效） ----
    xs, ys, grid, elev_source = om.fetch_elevation_smart(
        proj, half_w, half_h)
    elev = (xs, ys, grid)
    mask_parts = list(buildings) + [p for k, p in areas
                                    if k in ("paved", "residential")]
    mask = unary_union(mask_parts) if mask_parts else None
    canopy, veg_note = om.fetch_canopy(proj, half_w, half_h, mask)
    print(f"冠层分级面 {len(canopy)}，来源 {veg_note}")
    mark("elevation_canopy_grading")

    # ---- 3. 自下往上：地面身份 → 低/中层证据绿 → 冠层 ----
    # 低带格先载（证据门与文献门共用）
    grid_lb = None
    try:
        import lidar_lowband as _lb
        grid_lb, lb_err = _lb.load_grid(proj, half_w, half_h)
        if grid_lb is None:
            print(f"低带数据缺席（具名）: {lb_err}")
    except Exception as e:
        print(f"低带载入跳过（具名）: {e}")

    # 文献门：forest_unknown/green_ground 经文献引擎判级，
    # 有证据落绿/暂定，无证据/reject 保持淡蓝（旧管线同门）。
    lit_faces = []
    lit_stats = None
    if grid_lb is not None:
        try:
            _targets = [(k, p) for k, p in areas
                        if k in ("forest_unknown", "green_ground")]
            if _targets:
                _new, lit_stats, _inf = _lb.infer_exposed_grades(
                    _targets, grid_lb, frame_poly=frame)
                lit_faces = [(k, p) for k, p in _new]
                print(f"文献门 {lit_stats}")
        except Exception as e:
            print(f"文献门跳过（具名）: {e}")
            lit_faces = []
    mark("literature_gate")

    faces = []
    gate_stats = {"green_kept_m2": 0.0, "green_to_pending_m2": 0.0,
                  "green_to_provisional_m2": 0.0,
                  "green_capped406_m2": 0.0,
                  "lit_green_m2": 0.0, "lit_pale_m2": 0.0}
    # 地面层 + 容器底：organize 身份面。未知林/植被地面已交
    # 文献门，不在此重复；结构 forest 只作冠层暂定。
    residential_container = []
    for kind, poly in areas:
        if kind == "residential" and not args.diagnose_v02:
            # 住宅身份层容器：本身不认领、不填橄榄；内部建筑/
            # 铺装/草坪/园等定义对象各自先认领，未知留白待勘。
            residential_container.append(poly.intersection(frame))
            continue
        if kind == "residential":
            residential_container.append(poly.intersection(frame))
        if kind in ("forest_unknown", "green_ground") and lit_faces:
            continue
        if kind == "forest_unknown":
            kind = "veg_pending"
        elif kind == "forest":
            kind = "forest_provisional"
        elif kind in GREEN_KINDS:
            kind = "veg_pending"  # organize 绿无低层证据 → 待定
        faces.append(mkface(kind, poly, LAYER_GROUND if kind=="residential" else layer_of(kind),
                            "organize", "osm_identity"))
    # 文献门产出：绿=有文献/低带证据（低/中层），淡蓝=冠层层
    for kind, poly in lit_faces:
        if kind == "forest":
            kind = "forest_provisional"
        faces.append(mkface(kind, poly, layer_of(kind),
                            "literature_gate", "lit27m"))
        if kind in GREEN_KINDS:
            gate_stats["lit_green_m2"] += poly.area
        elif kind in ("veg_pending", "forest_provisional"):
            gate_stats["lit_pale_m2"] += poly.area
    # 正射身份层：草坪（park 面）是地面层，先认领不被绿盖。
    ortho_faces = []
    _oi_ref = None
    try:
        from ortho_identity import OrthoIdentity
        oi = _oi_grid if (_oi_grid is not None and _oi_grid.ok) else \
            OrthoIdentity(proj, half_w, half_h, esri=_oi_early)
        if oi.ok:
            _zk = ("park", "forest", "forest_unknown", "campus", "open") \
                if args.diagnose_v02 else \
                ("park", "forest", "forest_unknown", "campus", "open",
                 "residential")
            zones = [p for k, p in areas if k in _zk]
            planes = [p for k, p in areas
                      if k in ("paved", "paved_trees")]
            ofaces, ostats = oi.faces(
                zones, planes, [], [], overlay=True,
                veg_zones_xy=planes,
                forest_lawn_zones_xy=[p for k, p in areas
                                      if k in ("forest",
                                               "forest_unknown")])
            ortho_faces = [(k, p) for k, p, _a in ofaces]
            _oi_ref = oi
            print(f"正射身份面 {len(ortho_faces)} {ostats}")
        else:
            print(f"正射身份层不可用: {OrthoIdentity.LAST_STATUS}")
    except Exception as e:
        print(f"正射身份层跳过（具名）: {e}")
    mark("ortho_identity")
    # 件1：campus 不当硬地 + 假床候选回流。planting_bed 在
    # campus 容器内且带体确认硬地（paved/construction/建筑，
    # 不含 campus）缓冲重叠 <50% → 假床，回流待定候选，
    # 不作地面橄榄认领（2026-12-25 UBC 假床账口径）。
    if 1 in ITEMS:
        import kind_sets as _ks1
        _campus_u = unary_union([p for k, p in areas if k in _ks1.CONTAINER_KINDS and k == "campus"]) \
            if any(k == "campus" for k, _ in areas) else None
        _belt = [p for k, p in areas if k in _ks1.BELT_HARD_KINDS] + list(buildings)
        _belt_buf = unary_union(_belt).buffer(3.0) if _belt else None
        _reflux, _kept_beds = [], []
        for k, p in ortho_faces:
            if k == "planting_bed" and _campus_u is not None \
                    and p.intersection(_campus_u).area > 0.5 * p.area:
                _share = (p.intersection(_belt_buf).area / p.area
                          if _belt_buf is not None and p.area else 0.0)
                if fake_bed_reflux_decision(True, _share):
                    _reflux.append(p); continue
            _kept_beds.append((k, p))
        ortho_faces = _kept_beds
        for p in _reflux:
            faces.append(mkface("veg_pending", p, LAYER_CANOPY,
                                "fake_bed_reflux", "campus_container_bed"))
        detail_stats["item1"] = {
            "campus_area_m2": round(_campus_u.area, 1) if _campus_u else 0.0,
            "fake_bed_reflux_n": len(_reflux),
            "fake_bed_reflux_m2": round(sum(p.area for p in _reflux), 1),
            "note": "campus只作容器不入硬地集；假床回流待定不填橄榄"}
    # 件7：正射草坪证据登记（黄默认依据账）
    if 7 in ITEMS:
        _lawn_ev = [p for k, p in ortho_faces if k == "park"]
        _park_u7 = unary_union([p for k, p in areas if k == "park"]) \
            if any(k == "park" for k, _ in areas) else None
        detail_stats["item7"] = {
            "ortho_lawn_evidence_m2": round(
                unary_union(_lawn_ev).area, 1) if _lawn_ev else 0.0,
            "park_container_m2": round(_park_u7.area, 1) if _park_u7 else 0.0,
            "note": "park黄=证据草坪+容器默认两部分，终局分账见metrics"}
    for k, p in ortho_faces:
        # ortho park=草坪地面；planting_bed=栽植地面；
        # green_ground=植被地面身份，未经文献门只作冠层待定
        faces.append(mkface(k, p, LAYER_GROUND if k in
                            ("park", "planting_bed") else LAYER_CANOPY,
                            "ortho_identity", "ortho_lawn_evidence"))

    # 低/中层：冠层结构候选过证据门。低带裁决先调级，
    # 证据门再验：无低带覆盖/地面回波不足 → 淡蓝待定；
    # 份额在 405 区（<0.028）→ 暂定淡蓝；份额只支撑
    # 406 时 408/410 封顶 406；有证据才留绿。
    records = []
    if canopy:
        import generalisation as _gen
        records = _gen.grade_canopy_faces(
            canopy, areas, org_meta.get("area_meta"),
            [cs for _h, cs in roads])
        if grid_lb is not None:
            try:
                lb_stats, _c = _lb.apply_lowband(records, grid_lb)
                print(f"低带裁决 {lb_stats}")
            except Exception as e:
                print(f"低带裁决跳过（具名）: {e}")
    mark("grading_in_zone")
    # 块级证据门：林分级份额太粗（大面平均过门、绿过绘
    # 实测 394k），冠层候选面整批过文献门 27 m 块逐块判：
    # 速度档绿=有低层证据留绿，405 档=暂定淡蓝，
    # reject/无采样=待定淡蓝。低带份额门作前置粗筛保留记账。
    # 冠层候选先裁入可分级身份区（林地/公园/校园/植被地面），
    # 扣除地面身份区——冠层不跨区生成（v0.1 区界保留）。
    _zone_kinds = ("forest", "forest_unknown",
                   "green_ground", "orchard")  # park容器不整进分级区：进区淡蓝淹没实测37.8%
    _zone = unary_union([p for k, p in areas
                         if k in _zone_kinds]) \
        if any(k in _zone_kinds for k, _ in areas) else frame
    # v0.4 植被修：park/open 容器内有冠层实存处 = 林地身份
    # 候选（冠层定身份范围、证据门定绿/淡蓝），不是容器整
    # 区认领。无冠层处仍草坪黄，不淹没。
    _park_open = [p for k, p in areas if k in ("park", "open", "campus")]
    _canopy_extent = unary_union([r["poly"] for r in records]) if records else None
    veg_diag = {"zone_before_m2": round(_zone.area,1)}
    if _park_open and _canopy_extent is not None:
        _po = unary_union(_park_open)
        _extra_all = _canopy_extent.intersection(_po).difference(_zone)
        veg_diag["canopy_stand_in_park_open_extra_m2"] = round(_extra_all.area,1)
        _bins={}
        for _r in records:
            _a=_r["poly"].intersection(_po).difference(_zone).area
            if _a>0:
                _b=f"{int((_r.get('mean_frac') or 0)*10)/10:.1f}"
                _bins[_b]=round(_bins.get(_b,0.0)+_a,1)
        veg_diag["extra_by_mean_frac_bin_m2"]=_bins
        # 身份界：覆盖率>=0.6 的连片冠层不是疏林草坪，
        # 入林地身份区过证据门；<0.6 留草坪黄+单株符号。
        _hi=[_r["poly"] for _r in records if (_r.get("mean_frac") or 0)>=0.6]
        veg_diag["extra_mode"]=args.extra_mode
        if _hi:
            _extra=unary_union(_hi).intersection(_po).difference(_zone)
            veg_diag["hi_cover_extra_m2"]=round(_extra.area,1)
            _extra_geom=_extra
            # 独立身份核验（GPT: 0.6只生成候选）：候选须有
            # 非冠层覆盖率的独立支持，且不落硬地/住宅容器。
            # 支持=邻接既有林地身份区(连片林分) 或 正射植被
            # 地面(green_ground/planting_bed) 或 文献门林面邻接。
            _res_u=unary_union(residential_container) if residential_container else None
            _hard_pre=[p for k,p in areas if k in GROUND_KINDS]+list(buildings)
            _hard_u=unary_union(_hard_pre) if _hard_pre else None
            _ortho_veg=[p for k,p in ortho_faces if k in ("green_ground","planting_bed")]
            _support_parts=[_zone.buffer(5.0)]
            if _ortho_veg: _support_parts.append(unary_union(_ortho_veg).buffer(5.0))
            _support=unary_union(_support_parts)
            _verified=_extra.intersection(_support)
            if _res_u is not None: _verified=_verified.difference(_res_u)
            if _hard_u is not None: _verified=_verified.difference(_hard_u.buffer(2.0))
            _rejected=_extra.difference(_verified)
            def _centroids(g,n=5):
                ps=sorted(_polys(g),key=lambda q:-q.area)[:n]
                return [{"area_m2":round(q.area,1),
                         "centroid_xy":[round(q.centroid.x,1),round(q.centroid.y,1)]}
                        for q in ps]
            _hard_hit=_extra.intersection(_hard_u) if _hard_u is not None else None
            _res_hit=_extra.intersection(_res_u) if _res_u is not None else None
            veg_diag["extra_verification"]={
              "candidate_m2":round(_extra.area,1),
              "verified_m2":round(_verified.area,1),
              "rejected_m2":round(_rejected.area,1),
              "support_rule":"adjacent_existing_forest_zone_5m OR ortho_veg_ground_5m; minus residential_container; minus hard_ground_building_buffer2m",
              "sample_classes":{
                "high_canopy_hard_ground":{"area_m2":round(_hard_hit.area,1) if _hard_hit else 0.0,
                                           "examples":_centroids(_hard_hit) if _hard_hit else []},
                "courtyard_residential_trees":{"area_m2":round(_res_hit.area,1) if _res_hit else 0.0,
                                               "examples":_centroids(_res_hit) if _res_hit else []},
                "true_stand_verified":{"area_m2":round(_verified.area,1),
                                       "examples":_centroids(_verified)},
                "rejected_no_independent_support":{"area_m2":round(_rejected.area,1),
                                                  "examples":_centroids(_rejected)}}}
            # v0.8 第一步划绿地：面内证据定身份，邻接降为先验。
            # 候选连通片逐片算正射植被/铺装份额+低带份额；
            # 环岛/隔离带（小片被铺装环绕且植被实存）直接520。
            # v0.8.4 官方 soft landscape（管理身份独立源，
            # 非地面真值；Abacus PDDL 口径本地核验用，
            # 不随包分发）。路径 env 优先，缺失具名跳过。
            _official_u=None; _official_plant_u=None
            _off_path=os.environ.get("ORIMAP_OFFICIAL_SOFT") or \
                os.path.expanduser("~/workspace/proactivity/"
                "pipeline-rebuild-2026-12-29/veg-v082/"
                "ubc-official/ubcv_landscape_soft.geojson")
            if os.path.exists(_off_path):
                try:
                    from shapely.geometry import shape as _shape
                    from shapely.ops import transform as _tf
                    _soft=json.load(open(_off_path))
                    _all=[]; _plant=[]
                    for _f in _soft.get("features",[]):
                        if not _f.get("geometry"): continue
                        _g=_tf(lambda xs,ys,zs=None: (
                            [proj(y,x)[0] for x,y in zip(xs,ys)],
                            [proj(y,x)[1] for x,y in zip(xs,ys)]),
                            _shape(_f["geometry"]))
                        _g=_g.intersection(frame)
                        if _g.is_empty or _g.area<0.05: continue
                        _t=(_f.get("properties") or {}).get("LSSOFT_TYPE") or ""
                        # 只有 Wild 是林地身份证据；Lawn 应判
                        # 401、PlantingBed 应判 520 候选，均不
                        # 消解为林地绿（防官方层整片涂绿）
                        if _t=="Wild":
                            _all.append(_g)
                        if "Planting" in _t or "Garden" in _t:
                            _plant.append(_g)
                    _official_u=unary_union(_all) if _all else None
                    _official_plant_u=unary_union(_plant) if _plant else None
                except Exception as _eo:
                    print(f"官方soft层跳过（具名）: {_eo}")
            _osm_green_u=unary_union([p for k,p in areas if k in
                ("forest","green_ground","orchard")]) if any(
                k in ("forest","green_ground","orchard")
                for k,_ in areas) else None
            _osm_hard_u=unary_union([p for k,p in areas if k in
                ("paved","paved_trees","track","construction")]
                +list(buildings)) if buildings else None
            _cross_tot={}
            _gf_pass=[]; _gf_reject=[]; _gf_pending=[]
            _island520=[]; _gf_rows=[]; _gf_geoms=[]
            _paved_parts=[p for k,p in areas if k in ("paved","paved_trees","track")]
            try:
                from shapely.geometry import LineString as _LSi
                _paved_parts += [_LSi(cs).buffer(2.5) for _h,cs in roads if len(cs)>=2]
            except Exception:
                pass
            _paved_u=unary_union(_paved_parts) if _paved_parts else None
            _bld_u2=unary_union(buildings) if buildings else None
            _units=[]
            for _r in records:
                if (_r.get("mean_frac") or 0) < 0.6: continue
                _u=_r["poly"].intersection(_extra)
                _units.extend(_polys(_u))
            if not _units: _units=_polys(_extra)
            for _ci,_comp in enumerate(_units,1):
                if _comp.area<1.0: continue
                _shares={c:None for c in range(6)}; _cells=0
                _coverage=None
                if _oi_ref is not None and getattr(_oi_ref,"ok",False):
                    try:
                        _m=_oi_ref._xy_to_grid_rc([_comp]); _cells=int(_m.sum())
                        if _cells:
                            for _c in range(6):
                                _shares[_c]=float(((_oi_ref.cls==_c) & _m).sum()/_cells)
                            _coverage=min(1.0,_cells/max(_comp.area,1e-9))
                    except Exception:
                        _shares={c:None for c in range(6)}; _coverage=None
                _veg_share=(None if _shares[2] is None
                            else _shares[2]+_shares[3])
                _paved_share=_shares[1]
                _lb_share=None
                if grid_lb is not None:
                    try:
                        _fe=grid_lb.unit_feats(grid_lb.poly_to_en(_comp)) or {}
                        _lb_share=_fe.get("lb_share_c3", _fe.get("lb_share"))
                    except Exception:
                        _lb_share=None
                _adj = _comp.intersection(_support).area/max(_comp.area,1e-9)
                _ring_paved=0.0
                if _paved_u is not None and _comp.area<5000:
                    _ring=_comp.buffer(3.0).difference(_comp)
                    _ring_paved=_ring.intersection(_paved_u).area/max(_ring.area,1e-9) if _ring.area else 0.0
                _bld_share=(_comp.intersection(_bld_u2).area/_comp.area
                            if _bld_u2 is not None else 0.0)
                def _shr(u):
                    return (_comp.intersection(u).area/_comp.area
                            if u is not None else None)
                _cross=cross_resolve_unk(_comp.area,_shares[0],
                    _coverage,lidar_lb_share=_lb_share,
                    lidar_has_data=(_lb_share is not None),
                    official_soft_share=_shr(_official_u),
                    official_planting_share=_shr(_official_plant_u),
                    osm_green_share=_shr(_osm_green_u),
                    osm_hard_share=_shr(_osm_hard_u))
                for _k,_v in _cross["by_source_m2"].items():
                    _cross_tot[_k]=round(_cross_tot.get(_k,0.0)+_v,1)
                _dec=internal_veg_decision(_veg_share,_paved_share,
                    _veg_share is not None,_coverage,_shares[0],
                    cross=_cross)
                _isl=island520_decision(_comp.area,_ring_paved,
                    _veg_share,_paved_share,_shares[5],
                    _bld_share,_coverage,_shares[0],cross=_cross)
                if _isl["decision"]=="island520":
                    _decision="island520"; _reason=_isl["reason"]
                    _ground="green"; _istatus="confirmed"
                    _run="restricted_520"
                elif _dec["decision"]=="green_identity":
                    _decision="green_identity"; _reason=_dec["reason"]
                    _ground="green"; _istatus="confirmed"
                    _run="pending_grade"
                elif _dec["decision"]=="identity_pending":
                    _decision="identity_pending"; _reason=_dec["reason"]
                    _ground="pending"; _istatus="pending"; _run="pending"
                else:
                    _decision="reject_internal_evidence"
                    _reason=_dec["reason"]; _ground="not_green"
                    _istatus="rejected"; _run="n/a"
                def _r3(v): return round(v,3) if v is not None else None
                _row={"candidate_id":f"gf{_ci:04d}",
                      "area_m2":round(_comp.area,1),
                      "centroid_xy":[round(_comp.centroid.x,1),round(_comp.centroid.y,1)],
                      "ortho_cells":_cells,
                      "ortho_coverage_ratio":_r3(_coverage),
                      "ortho_veg_share":_r3(_veg_share),
                      "ortho_lawn_share":_r3(_shares[2]),
                      "ortho_vegd_share":_r3(_shares[3]),
                      "ortho_paved_share":_r3(_paved_share),
                      "ortho_soil_share":_r3(_shares[4]),
                      "ortho_unknown_share":_r3(_shares[0]),
                      "ortho_water_share":_r3(_shares[5]),
                      "building_share":round(_bld_share,3),
                      "lowband_share":round(float(_lb_share),4) if _lb_share is not None else None,
                      "adjacency_prior_share":round(_adj,3),
                      "ring_paved_share":round(_ring_paved,3),
                      "old_adjacency_supported_m2":round(_comp.intersection(_verified).area,1),
                      "decision":_decision,"decision_reason":_reason,
                      "ground_identity":_ground,
                      "identity_status":_istatus,
                      "runnability_status":_run,
                      "island520_basis":(_isl["reason"]
                          if _decision=="island520" else None),
                      "access_status":_isl.get("access_status"),
                      "restriction_evidence":_isl.get(
                          "restriction_evidence"),
                      "cross_by_source_m2":_cross["by_source_m2"],
                      "bounds":_dec.get("bounds")}
                _gf_rows.append(_row); _gf_geoms.append(_comp)
                if _decision=="island520": _island520.append(_comp)
                elif _decision=="green_identity": _gf_pass.append(_comp)
                elif _decision=="identity_pending": _gf_pending.append(_comp)
                else: _gf_reject.append(_comp)
            _recon=reconcile_nested_decisions(
                _gf_pass,_gf_pending,_gf_reject,_island520)
            _gf_u=_recon["green"]; _isl_u=_recon["island"]
            _pend_u=_recon["pending"]
            veg_diag["nested_reconciliation"]=_recon["stats"]
            # P1 hard buffer 分开记：互斥顺序分解被拒区
            _rej_rest=_rejected
            def _take(g,cutter):
                if g is None or cutter is None: return 0.0,g
                hit=g.intersection(cutter); return hit.area,g.difference(cutter)
            _rh_area,_rej_rest=_take(_rej_rest,_hard_u)
            _rb_area,_rej_rest=_take(_rej_rest,
                _hard_u.buffer(2.0) if _hard_u is not None else None)
            _rr_area,_rej_rest=_take(_rej_rest,_res_u)
            veg_diag["rejected_decomposition"]={
              "rejected_m2":round(_rejected.area,1),
              "rejected_actual_hard_overlap_m2":round(_rh_area,1),
              "rejected_hard_buffer_only_m2":round(_rb_area,1),
              "rejected_residential_m2":round(_rr_area,1),
              "rejected_no_support_m2":round(_rej_rest.area,1) if _rej_rest else 0.0,
              "closure_delta_m2":round(_rh_area+_rb_area+_rr_area
                  +(_rej_rest.area if _rej_rest else 0)-_rejected.area,2)}
            veg_diag["green_first_identity"]={
              "rule":"v0.8.4 bounds Vmin>=0.30/Pmax<=0.20 confirm, Vmax<0.30/Pmin>0.20 reject, else pending; UNK cross-resolved by LiDAR/official-soft/OSM (max not sum); nested green/island conflict->pending; island520 independent restriction channel, ring-only candidate needs bounds pass",
              "candidate_m2":round(_extra.area,1),
              "green_identity_m2":round(_gf_u.area,1) if _gf_u else 0.0,
              "island520_m2":round(_isl_u.area,1) if _isl_u else 0.0,
              "identity_pending_m2":round(_pend_u.area,1) if _pend_u else 0.0,
              "rejected_internal_m2":round(unary_union(_gf_reject).area,1) if _gf_reject else 0.0,
              "unk_cross_resolved_by_source_m2":_cross_tot,
              "official_soft_in_frame_m2":round(_official_u.area,1) if _official_u else 0.0,
              "components_n":len(_gf_rows),"identity_units":"canopy_record_pieces_mean_frac>=0.6 (boundary preserved)",
              "identity_layer_note":"ground_identity=green独立于runnability; 低带缺失等级pending身份保留; veg_pending不否认身份",
              "ab_vs_adjacency_C":{
                "old_adjacency_supported_m2":round(_verified.area,1),
                "new_identity_m2":round(_gf_u.area,1) if _gf_u else 0.0,
                "intersection_m2":round(_gf_u.intersection(_verified).area,1) if _gf_u else 0.0,
                "new_only_m2":round(_gf_u.difference(_verified).area,1) if _gf_u else 0.0,
                "old_only_rejected_by_internal_m2":round(_verified.difference(_gf_u).area,1) if _gf_u else round(_verified.area,1),
                "note":"A/B同候选池; verified改名adjacency_supported(非独立验证)"},
              "components_top":sorted(_gf_rows,key=lambda r:-r["area_m2"])[:20]}
            veg_diag["_gf_rows"]=_gf_rows
            veg_diag["_gf_geoms"]=_gf_geoms
            veg_diag["_green_first_geom"]=_gf_u
            veg_diag["_identity_pending_geom"]=_pend_u
            veg_diag["_island520_geom"]=_isl_u
            veg_diag["_extra_geom"]=_extra
            veg_diag["_extra_verified_geom"]=_verified
            veg_diag["_extra_rejected_geom"]=_rejected
            veg_diag["_support_geom"]=_support
            veg_diag["_zone_before_hard_geom"]=_zone
            if args.extra_mode=="cover06":
                _zone=unary_union([_zone,_extra])
            elif args.extra_mode=="cover06_verified":
                _zone=unary_union([_zone,_verified])
            elif args.extra_mode=="green_first" and _gf_u is not None:
                _zone=unary_union([_zone,_gf_u])
            # none: 基线不扩区
    veg_diag["zone_after_m2"] = round(_zone.area,1)
    print("植被身份区诊断", {k: v for k, v in veg_diag.items() if not k.startswith("_")})
    _hard = [p for k, p in areas if k in GROUND_KINDS] \
        + list(buildings) \
        + [p for k, p in ortho_faces if k in ("park",
                                             "planting_bed")]
    if _hard:
        _zone = _zone.difference(unary_union(_hard))
    canopy_targets = []
    for r in records:
        r = dict(r)
        r["poly"] = r["poly"].intersection(_zone)
        if r["poly"].is_empty or r["poly"].area < 1.0:
            continue
        kind, poly = r["kind"], r["poly"]
        if kind in GREEN_KINDS:
            lb = r.get("lb") or {}
            share = lb.get("lb_share_c3")
            if share is None:
                share = lb.get("lb_share")
            # 低带三态：无数据≠读到无≠读到有。无数据→待定
            # （不判无植被）；读到无→暂定淡蓝；读到有→过门。
            if r.get("lb_status") != "ok" or share is None:
                lb_state = "no_data"
                gate_stats["green_to_pending_m2"] += poly.area
                faces.append(mkface("veg_pending", poly, LAYER_CANOPY,
                                    "canopy_lowband", lb_state))
                continue
            if share < LB_406_MIN:
                lb_state = "read_none"
                gate_stats["green_to_provisional_m2"] += poly.area
                faces.append(mkface("forest_provisional", poly,
                                    LAYER_CANOPY,
                                    "canopy_lowband", lb_state))
                continue
            lb_state = "read_present"
        canopy_targets.append(("forest_unknown", poly))
    if canopy_targets and grid_lb is not None:
        try:
            _new, _cst, _inf = _lb.infer_exposed_grades(
                canopy_targets, grid_lb, frame_poly=frame)
            print(f"冠层块级证据门 {_cst}")
            gate_stats["canopy_gate"] = {
                k: _cst.get(k) for k in
                ("faces_in", "area_in_m2", "area_graded_m2",
                 "area_provisional405_m2", "area_pending_m2",
                 "by_grade_m2")}
            gate_stats["canopy_gate"]["delta_m2"] = _cst.get(
                "area_conservation_delta_m2")
            for kind, poly in _new:
                if kind == "forest":
                    kind = "forest_provisional"
                if kind in GREEN_KINDS:
                    gate_stats["green_kept_m2"] += poly.area
                faces.append(mkface(kind, poly, layer_of(kind),
                                    "canopy_gate", "lit27m"))
        except Exception as e:
            print(f"冠层证据门失败（具名，全部转待定）: {e}")
            for _k, poly in canopy_targets:
                faces.append(mkface("veg_pending", poly, LAYER_CANOPY,
                                    "canopy_gate", "gate_failed"))
    elif canopy_targets:
        for _k, poly in canopy_targets:
            faces.append(mkface("veg_pending", poly, LAYER_CANOPY,
                                "canopy_gate", "no_lowband_grid"))
    print(f"证据门 {gate_stats}")
    mark("identity_zones_classified")

    # ---- 诊断：两门绿去向（Claude 26,000㎡ 追踪） ----
    _lit_green = [f["geom"] for f in faces
                  if f["source"] == "literature_gate"
                  and f["kind"] in GREEN_KINDS]
    _can_green = [f["geom"] for f in faces
                  if f["source"] == "canopy_gate"
                  and f["kind"] in GREEN_KINDS]
    _lg = unary_union(_lit_green) if _lit_green else None
    _cg = unary_union(_can_green) if _can_green else None
    def _gate4(src):
        gs=[f["geom"] for f in faces if f["source"]==src and f["kind"] in GREEN_KINDS]
        allg=[f["geom"] for f in faces if f["source"]==src]
        gu=unary_union(gs) if gs else None
        au=unary_union(allg) if allg else None
        return {"green_raw_sum_m2":round(sum(g.area for g in gs),1),
                "green_union_m2":round(gu.area,1) if gu else 0.0,
                "green_intra_overlap_m2":round(sum(g.area for g in gs)-(gu.area if gu else 0),1),
                "all_raw_sum_m2":round(sum(g.area for g in allg),1),
                "all_union_m2":round(au.area,1) if au else 0.0,
                "all_intra_overlap_m2":round(sum(g.area for g in allg)-(au.area if au else 0),1),
                "faces_n":len(allg)}
    _g1,_g2=_gate4("literature_gate"),_gate4("canopy_gate")
    gate_diag = {
        "gate_four_stats":{"gate1_literature":_g1,"gate2_canopy":_g2,
          "inter_gate_green_intersection_m2":round(_lg.intersection(_cg).area,1) if _lg and _cg else 0.0,
          "final_unique_green_union_m2":round(unary_union([g for g in (_lg,_cg) if g]).area,1) if (_lg or _cg) else 0.0,
          "duplicate_accounting_m2":round(_g1["green_raw_sum_m2"]+_g2["green_raw_sum_m2"]-(unary_union([g for g in (_lg,_cg) if g]).area if (_lg or _cg) else 0),1),
          "note":"duplicate=raw sums - final union = intra overlaps + inter intersection (identity, check in report)"},
        "lit_green_union_m2": round(_lg.area, 1) if _lg else 0.0,
        "canopy_green_union_m2": round(_cg.area, 1) if _cg else 0.0,
        "gate_green_overlap_m2": round(
            _lg.intersection(_cg).area, 1) if _lg and _cg else 0.0,
        "gate_green_union_m2": round(
            unary_union([g for g in (_lg, _cg) if g]).area, 1)
        if (_lg or _cg) else 0.0,
        "residential_container_m2": round(
            unary_union(residential_container).area, 1)
        if residential_container else 0.0,
        "area_conservation": {
            "literature_gate_delta_m2": (lit_stats or {}).get(
                "area_conservation_delta_m2"),
            "canopy_gate_delta_m2": (gate_stats.get("canopy_gate")
                                     or {}).get("delta_m2"),
            "note": "delta=accounted-in；负值=27m块单元未覆盖"
                    "整面/帧裁切的未记账余部，见报告"},
    }
    # canopy delta from raw stats if present
    print(f"两门绿诊断 {gate_diag}")

    # 环岛/隔离带绿化520（实勘裁定2026-12-30：餐厅门口环岛
    # 内绿植不可踩）+ 既有 island/planting_bed 本在520口径。
    _isl_g = veg_diag.pop("_island520_geom", None)
    _gf_g = veg_diag.pop("_green_first_geom", None)
    _pend_g = veg_diag.pop("_identity_pending_geom", None)
    if _isl_g is not None:
        for _p in _polys(_isl_g):
            faces.append(mkface("garden", _p, LAYER_GROUND,
                                "island520", "ring_paved_isolation_belt_520",
                                ground_identity="green",
                                identity_status="confirmed",
                                runnability_status="restricted_520"))
    # P0-1 独立绿地身份兜底面：身份已确认、等级未定处以
    # veg_pending 认领未被地面/绿/暂定认领的余部；被先认领
    # 部分在 transition ledger 记去向，身份不因等级 pending 丢失。
    if _gf_g is not None:
        for _p in _polys(_gf_g):
            faces.append(mkface("veg_pending", _p, LAYER_CANOPY,
                                "green_identity_layer",
                                "ground_identity=green;grade_pending",
                                ground_identity="green",
                                identity_status="confirmed",
                                runnability_status="pending_grade"))
    # v0.8.2 P0: identity_pending 明确终局输出。淡蓝呈现
    # 但 ground=pending/identity=pending，不冒充绿地身份；
    # 冠层层认领在 park/campus/open 容器底之上，不被默认
    # 黄/白吞；地面证据(铺装/建筑/草坪证据/520)仍优先，
    # 被认领部分在 transition ledger 记终局去向。
    if _pend_g is not None:
        for _p in _polys(_pend_g):
            faces.append(mkface("veg_pending", _p, LAYER_CANOPY,
                                "green_identity_pending",
                                "identity_pending_no_fill",
                                ground_identity="pending",
                                identity_status="pending",
                                runnability_status="pending"))
    detail_stats["identity_pending_output"]={
        "candidate_m2":round(_pend_g.area,1) if _pend_g else 0.0,
        "note":"veg_pending淡蓝呈现,ground/identity=pending;容器底之上地面证据之下;去向见ledger"}
    detail_stats["island520"]={"candidate_island_m2":round(_isl_g.area,1) if _isl_g else 0.0,
        "note":"island/planting_bed已在OLIVE_520口径; 新增环岛隔离带按garden入520"}
    # 件6：住宅余部口径（裁定 2026-12-10：独立住宅块闭
    # 橄榄、联排/公寓单体开敞底）。close_residential_blocks
    # 街区闭合判型；块面只填证据对象认领后的余部（层级低于
    # 地面证据）；未落块种子=未知余部，具名 residential_pending
    # 灰紫待定色，不与 405 白/草坪黄/橄榄混读，不填假色。
    if 6 in ITEMS:
        try:
            from shapely.geometry import LineString as _LS6
            _meta6 = org_meta.get("area_meta") or [{}] * len(areas)
            if len(_meta6) < len(areas):
                # 已知不变量：areas 尾追加面无 meta，补空 dict
                # 具名，不 zip 截断（2026-11-18 教训）
                _meta6 = list(_meta6) + [{}] * (len(areas) - len(_meta6))
            _meta6 = list(_meta6)[:len(areas)]
            _rl = [_LS6(cs) for _h, cs in roads if len(cs) >= 2]
            _a6, _m6, _st6, _th6, _can6 = _gen_roads.close_residential_blocks(
                list(areas), list(_meta6), buildings, _rl, frame)
            _blocks = [p for k, p in _a6 if k == "residential"]
            for p in _blocks:
                faces.append(mkface("residential", p, LAYER_GROUND - 50,
                                    "residential_block_closure", "detached_block_olive520"))
            for p in _th6:
                faces.append(mkface("open", p, LAYER_GROUND - 60,
                                    "townhouse_open_base", "townhouse_apartment"))
            _can_u = unary_union(_can6).intersection(frame) if _can6 else None
            if _can_u is not None:
                _covered = [p for p in _blocks] + list(_th6)
                if _covered:
                    _can_u = _can_u.difference(unary_union(_covered))
                for p in _polys(_can_u):
                    if p.area >= 1.0:
                        faces.append(mkface("residential_pending", p, 50,
                                            "residential_remainder", "unknown_no_fill"))
            for _pal in om.PALETTES.values():
                _pal["residential_pending"] = "#C9B8D8"
            detail_stats["item6"] = {**{k: (round(v,1) if isinstance(v,float) else v)
                                        for k,v in _st6.items()},
                "townhouse_blocks_n": len(_th6),
                "pending_remainder_candidate_m2": round(_can_u.area,1) if _can_u else 0.0,
                "pending_color": "#C9B8D8 灰紫（区别405白/401黄/520橄榄/淡蓝）"}
        except Exception as _e:
            print(f"件6住宅闭合跳过（具名）: {_e}")
            detail_stats["item6"] = {"error": str(_e)}
    # 件2：410 守卫（c3≥0.10 佐证，否则封顶 408/veg_walk；
    # QE 链口径，0.10 未实地标定具名）。无 c3 数据时
    # guard_not_applied 明记，不冒充生效。
    if 2 in ITEMS:
        _g2 = {"veg_fight_in_m2": 0.0, "downgraded410_m2": 0.0,
               "kept410_m2": 0.0, "caliber": None}
        if grid_lb is not None and getattr(grid_lb, "has_c3", False):
            _g2["caliber"] = "c3>=0.10 (QE链,未实地标定)"
            for f in faces:
                if f["kind"] != "veg_fight": continue
                _g2["veg_fight_in_m2"] += f["geom"].area
                _feats = grid_lb.unit_feats(grid_lb.poly_to_en(f["geom"]))
                _share = (_feats or {}).get("lb_share_c3")
                if guard410_decision(_share, True) == "cap408":
                    f["kind"] = "veg_walk"
                    f["evidence"] += ";guard410_no_c3_cap408"
                    _g2["downgraded410_m2"] += f["geom"].area
                else:
                    _g2["kept410_m2"] += f["geom"].area
        else:
            _g2["caliber"] = "guard_not_applied_no_c3_data"
            _g2["veg_fight_in_m2"] = sum(f["geom"].area for f in faces
                                         if f["kind"] == "veg_fight")
        detail_stats["item2"] = {k: (round(v,1) if isinstance(v,float) else v)
                                 for k,v in _g2.items()}
    # ---- 4. 单遍拼图（全图只切一遍） ----
    _raw_green=[f["geom"].intersection(frame) for f in faces
                if f["kind"] in GREEN_KINDS+("veg_pending",
                                             "forest_provisional")]
    _raw_ground=[f["geom"].intersection(frame) for f in faces
                 if f["kind"] in GROUND_KINDS or f["kind"]=="park"]
    _raw_conflict=(unary_union(_raw_green).intersection(
        unary_union(_raw_ground)).area
        if _raw_green and _raw_ground else 0.0)
    partitioned, pstats = single_pass_partition(faces, frame)
    pstats["raw_identity_conflict_m2"]=round(_raw_conflict,1)
    pstats["raw_conflict_note"]=("分区前绿/淡蓝候选与地面候选交集;"
        "终局重叠另记 final_geometry_overlap_m2,冲突被优先级解决不等于不存在")
    if os.environ.get("ORIMAP_DUMP_PARTITION"):
        import pickle as _pk
        with open(os.path.join(args.out, "partition.pkl"), "wb") as _f:
            _pk.dump([(k, p.wkb) for k, p in partitioned], _f)
    mark("single_pass_partition")
    # 无压图校验：终局绿面与地面层认领面交集须为零
    _ground_u = unary_union([p for k, p in partitioned
                             if k in GROUND_KINDS or k == "park"]) \
        if any(k in GROUND_KINDS or k == "park"
               for k, _ in partitioned) else None
    _green_u = unary_union([p for k, p in partitioned
                            if k in GREEN_KINDS]) \
        if any(k in GREEN_KINDS for k, _ in partitioned) else None
    overlap_m2 = float(_ground_u.intersection(_green_u).area) \
        if _ground_u is not None and _green_u is not None else 0.0
    print(f"无压图校验 green∩ground = {overlap_m2:.3f} m²")
    print(f"分区面 {len(partitioned)}，认领 "
          f"{pstats['claimed_area_m2']:.0f} m² / 图框 "
          f"{frame_area:.0f} m²")

    # ---- 5. 指标（五账最小口径，终局几何上算） ----
    ka = pstats["kind_area_m2"]
    undecided = sum(ka.get(k, 0) for k in UNRESOLVED)
    provisional = ka.get("forest_provisional", 0)
    true_green = sum(ka.get(k, 0) for k in TRUE_GREEN)
    claimed_nonwhite = sum(v for k, v in ka.items()
                           if k not in WHITE_KINDS)
    building_area = sum(b.intersection(frame).area
                        for b in buildings)
    no_identity = max(0.0, frame_area - claimed_nonwhite
                      - building_area)
    veg_undecided = sum(ka.get(k,0) for k in UNRESOLVED if k!="residential_pending")
    res_undecided = ka.get("residential_pending",0)
    # 面积身份账闭合（GPT P0）：extra去向/no_identity五分类/
    # park默认黄正射构成。终局分区互斥，去向按终局kind交集。
    def _destination(geom):
        if geom is None or geom.is_empty: return {}
        d={}
        for _k,_p in partitioned:
            a=geom.intersection(_p).area
            if a>0.05: d[_k]=round(d.get(_k,0.0)+a,1)
        _pu=unary_union([_p for _k,_p in partitioned]) if partitioned else None
        un=geom.difference(_pu).area if _pu is not None else geom.area
        if un>0.05: d["_unclaimed"]=round(un,1)
        d["_total"]=round(geom.area,1)
        d["_closure_delta"]=round(sum(v for kk,v in d.items() if not kk.startswith("_"))+d.get("_unclaimed",0)-geom.area,2)
        return d
    _extra_g=veg_diag.pop("_extra_geom",None)
    _extra_v=veg_diag.pop("_extra_verified_geom",None)
    veg_diag["extra_destination_final_kinds"]=_destination(_extra_g)
    veg_diag["extra_verified_destination_final_kinds"]=_destination(_extra_v)
    # P0-4 完整 transition ledger 逐对象终局去向（STRtree 预筛）
    _gf_rows_all=veg_diag.pop("_gf_rows",[])
    _gf_geoms_all=veg_diag.pop("_gf_geoms",[])
    if _gf_rows_all:
        from shapely.strtree import STRtree as _STR
        _tree=_STR([_p for _k,_p in partitioned])
        for _row,_geom in zip(_gf_rows_all,_gf_geoms_all):
            _dest_geoms={}
            for _idx in _tree.query(_geom):
                _k,_p=partitioned[int(_idx)]
                _dest_geoms.setdefault(_k,[]).append(_p)
            _led=independent_ledger(_geom,_dest_geoms)
            _dest=_led["destination_by_kind_m2"]
            _uncl=_led["unclaimed_m2"]
            _row["final_destination_kinds_m2"]=_dest
            _row["claimed_by"]=(max(_dest,key=_dest.get)
                                if _dest else None)
            _row["unclaimed_m2"]=_uncl
            _row["overclaim_m2"]=_led["overclaim_m2"]
            _row["ledger_closed"]=_led["ledger_closed"]
            _row["ledger_status"]=_led["ledger_status"]
            _row["lost_to_other_m2"]=round(sum(
                v for k,v in _dest.items()
                if k not in GREEN_KINDS+("veg_pending",
                    "forest_provisional","garden")),1)
            _row["closure_delta_m2"]=_led["closure_delta_m2"]
            _row["claimed_sum_m2"]=_led["claimed_sum_m2"]
            _row["claimed_union_m2"]=_led["claimed_union_m2"]
            _row["overlap_m2"]=_led["overlap_m2"]
        _led_path=os.path.join(args.out,
            "green_first_transition_ledger.csv")
        _fields=["candidate_id","area_m2","centroid_xy","decision",
            "decision_reason","ground_identity","identity_status",
            "runnability_status","ortho_cells","ortho_coverage_ratio",
            "ortho_veg_share","ortho_lawn_share","ortho_vegd_share",
            "ortho_paved_share",
            "ortho_soil_share","ortho_unknown_share",
            "ortho_water_share","building_share","lowband_share",
            "adjacency_prior_share",
            "ring_paved_share","old_adjacency_supported_m2",
            "island520_basis",
            "claimed_by","lost_to_other_m2","unclaimed_m2",
            "overclaim_m2","ledger_closed","ledger_status",
            "closure_delta_m2","final_destination_kinds_m2"]
        with open(_led_path,"w",newline="") as _fh:
            _w=csv.DictWriter(_fh,fieldnames=_fields,
                              extrasaction="ignore")
            _w.writeheader()
            for _row in _gf_rows_all:
                _r=dict(_row)
                _r["final_destination_kinds_m2"]=json.dumps(
                    _row["final_destination_kinds_m2"],
                    ensure_ascii=False)
                _w.writerow(_r)
        veg_diag["green_first_transition_ledger"]=_gf_rows_all
        veg_diag["green_first_transition_ledger_csv"]=_led_path
        # v0.8.2: 行可重叠具名，raw sum/union/duplicate 分开；
        # 逐行闭合 != 候选池闭合，行和不可作面积账。
        _raw_sum=sum(g.area for g in _gf_geoms_all)
        _union_all=unary_union(_gf_geoms_all).area if _gf_geoms_all else 0.0
        _ids=[r["candidate_id"] for r in _gf_rows_all]
        _pair_n=0; _pair_area=0.0
        _gtree=_STR(_gf_geoms_all)
        for _i,_g in enumerate(_gf_geoms_all):
            for _j in _gtree.query(_g):
                _j=int(_j)
                if _j<=_i: continue
                _a=_g.intersection(_gf_geoms_all[_j]).area
                if _a>0.05:
                    _pair_n+=1; _pair_area+=_a
        _dec_sum={}
        for _d in sorted({r["decision"] for r in _gf_rows_all}):
            _gs=[g for r,g in zip(_gf_rows_all,_gf_geoms_all)
                 if r["decision"]==_d]
            _rs=sum(g.area for g in _gs)
            _un=unary_union(_gs).area if _gs else 0.0
            _dec_sum[_d]={"rows_n":len(_gs),
                "raw_sum_m2":round(_rs,1),"union_m2":round(_un,1),
                "duplicate_overlap_m2":round(_rs-_un,1)}
        veg_diag["green_first_ledger_summary"]={
            "rows_n":len(_gf_rows_all),
            "candidate_ids_unique":len(set(_ids))==len(_ids),
            "duplicate_candidate_ids_n":len(_ids)-len(set(_ids)),
            "rows_may_overlap":True,
            "rows_overlap_note":"行可重叠不可直接求和;逐行闭合!=候选池闭合;面积账用union",
            "candidate_raw_sum_m2":round(_raw_sum,1),
            "candidate_union_m2":round(_union_all,1),
            "duplicate_overlap_m2":round(_raw_sum-_union_all,1),
            "overlapping_row_pairs_n":_pair_n,
            "overlapping_row_pairs_area_m2":round(_pair_area,1),
            "max_abs_closure_delta_m2":max(
                abs(r["closure_delta_m2"]) for r in _gf_rows_all),
            "max_overclaim_m2":max(
                r.get("overclaim_m2",0.0) for r in _gf_rows_all),
            "overclaim_rows_n":sum(
                1 for r in _gf_rows_all
                if not r.get("ledger_closed",True)),
            "decisions_raw_sum_m2":{d:v["raw_sum_m2"]
                for d,v in _dec_sum.items()},
            "decisions":_dec_sum}
    _part_u=unary_union([_p for _k,_p in partitioned]) if partitioned else None
    _unclaimed_g=frame.difference(_part_u) if _part_u is not None else frame
    _bld_g=unary_union(buildings).intersection(frame) if buildings else None
    _res_g=unary_union(residential_container) if residential_container else None
    _unc_bld=_unclaimed_g.intersection(_bld_g) if _bld_g is not None else None
    _unc_rest=_unclaimed_g.difference(_bld_g) if _bld_g is not None else _unclaimed_g
    _unc_res=_unc_rest.intersection(_res_g) if _res_g is not None else None
    _unc_other=_unc_rest.difference(_res_g) if _res_g is not None else _unc_rest
    no_identity_five={
      "universe_note":"residential_pending终局 + 分区外未认领；五类互斥求和=universe",
      "identity_unclassified_residual_m2":round(res_undecided,1),
      "identity_geometry_gap_m2":round(_unc_bld.area,1) if _unc_bld else 0.0,
      "identity_geometry_gap_note":"建筑占地在分区外绘制，非身份缺失",
      "identity_missing_m2":round((_unc_res.area if _unc_res else 0)+_unc_other.area,1),
      "identity_missing_in_residential_container_m2":round(_unc_res.area,1) if _unc_res else 0.0,
      "identity_missing_other_m2":round(_unc_other.area,1),
      "identity_conflict_m2":round(_raw_conflict,1),
      "raw_identity_conflict_m2":round(_raw_conflict,1),
      "final_geometry_overlap_m2":round(overlap_m2,3),
      "identity_unmapped_m2":0.0,
      "unknown_kinds":pstats["unknown_kinds"],
      "identity_conflict_note":"raw冲突不入universe求和(已被优先级解决);终局重叠单列"}
    no_identity_five["universe_m2"]=round(res_undecided+_unclaimed_g.area,1)
    no_identity_five["closure_delta_m2"]=round(
        no_identity_five["identity_unclassified_residual_m2"]
        +no_identity_five["identity_geometry_gap_m2"]
        +no_identity_five["identity_missing_m2"]
        +no_identity_five["identity_unmapped_m2"]
        -no_identity_five["universe_m2"],2)
    _unc_by={}
    for _k,_p in areas:
        _a=_unclaimed_g.intersection(_p).area
        if _a>0.05: _unc_by[_k]=round(_unc_by.get(_k,0.0)+_a,1)
    no_identity_five["unclaimed_by_organize_kind_m2"]=_unc_by
    no_identity_five["unclaimed_note"]="分区外未认领按organize身份面交集分账(可重叠); 建筑底已被分区面认领故geometry_gap=0"
    detail_stats["no_identity_five"]=no_identity_five
    # 残差账（GPT/Claude P0）：分解式显式残差，不让读者自己发现
    _ev=veg_diag.get("extra_verification") or {}
    _cand=_ev.get("candidate_m2"); _ver=_ev.get("verified_m2"); _rej=_ev.get("rejected_m2")
    _hardhit=((_ev.get("sample_classes") or {}).get("high_canopy_hard_ground") or {}).get("area_m2")
    detail_stats["residual_ledger"]={
      "candidate_decomposition":{"candidate_m2":_cand,"verified_m2":_ver,"rejected_m2":_rej,
        "residual_m2":round(_cand-_ver-_rej,2) if None not in (_cand,_ver,_rej) else None},
      "rejected_vs_hardbuffer":{"rejected_m2":_rej,
        "decomposition":veg_diag.get("rejected_decomposition"),
        "note":"实际硬地交集/硬地2m缓冲独占/住宅/无支持互斥分解,见decomposition"},
      "verified_destination_residual_note":"31类残差=放行区终局非绿去向(park+unclaimed等), 见extra_verified_destination_final_kinds逐项",
      "park_yellow_decomposition_note":"park黄正射构成为1m格计数, 与终局面积差为格/面口径+取整, 精确格数见item7.park_default_ortho_cls_cells",
      "identity_missing_universe_note":"identity_missing=分区外未认领(路廊为主); no_identity_five.universe=residential_pending+未认领; 跨站数字(QE 71,028/UBC 34,156)不可混作同一口径"}
    # 道路/平台登记（本批不展开）：路廊独立认领账不改渲染
    try:
        from shapely.geometry import LineString as _LSr
        _rlines=[_LSr(cs) for _h,cs in roads if len(cs)>=2]
        _rbuf=unary_union(_rlines).buffer(5.0) if _rlines else None
        _corridor=_unclaimed_g.intersection(_rbuf) if _rbuf is not None else None
        detail_stats["road_platform_register"]={
          "road_corridor_claimed_m2":round(_corridor.area,1) if _corridor else 0.0,
          "road_corridor_note":"独立类别road_corridor_claimed建账, 保留identity_missing出处, 本批不改渲染/不并入道路面积; 绿化带不认领为铺装",
          "unclaimed_outside_corridor_m2":round(_unclaimed_g.area-(_corridor.area if _corridor else 0),1),
          "platform_construction_m2":round(ka.get("construction",0),1),
          "platform_open_m2":round(ka.get("open",0),1),
          "note":"道路和平台绿植解决完再处理(用户2026-12-30裁定)"}
    except Exception as _er:
        detail_stats["road_platform_register"]={"error":str(_er)}
    metrics = {
        "frame_area_m2": frame_area,
        "undecided_m2": round(undecided, 1),
        "undecided_share": round(undecided / frame_area, 4),
        "veg_undecided_m2": round(veg_undecided,1),
        "veg_undecided_share": round(veg_undecided/frame_area,4),
        "residential_identity_undecided_m2": round(res_undecided,1),
        "residential_identity_undecided_share": round(res_undecided/frame_area,4),
        "provisional405_m2": provisional,
        # v0.8.4: confirmed405 由终局几何实测（kind=forest
        # 即确认405面），不写死 0
        "confirmed405_m2": round(sum(p.area for k,p in partitioned
                                     if k=="forest"),1),
        "true_green_m2": round(true_green, 1),
        "olive520_m2": round(ka.get("garden", 0)
                             + ka.get("flowerbed", 0)
                             + ka.get("bed_lav", 0), 1),
        "no_identity_m2": round(no_identity, 1),
        "no_identity_share": round(no_identity / frame_area, 4),
    }
    # GPT双gate：技术完整 vs 身份覆盖，分开判不混账
    tech_reasons=[]; ident_reasons=[]
    if pstats["unknown_kinds"]:
        tech_reasons.append(f"unknown_kinds={pstats['unknown_kinds']}")
    if metrics["veg_undecided_share"] > 0.15:
        ident_reasons.append("veg_undecided>15%")
    if metrics["residential_identity_undecided_share"] > 0.05:
        ident_reasons.append("residential_identity_undecided>5%")
    if metrics["no_identity_share"] > 0.10:
        ident_reasons.append("no_identity>10%")
    # P1 技术门=强制守卫汇总，未验不PASS
    _led_sum=veg_diag.get("green_first_ledger_summary") or {}
    _pend_cand=(detail_stats.get("identity_pending_output") or {}).get(
        "candidate_m2",0.0)
    _pend_kept=sum(r["kept_m2"] for r in pstats["face_ledger"]
                   if r["source"]=="green_identity_pending")
    _pend_rows=[r for r in veg_diag.get(
        "green_first_transition_ledger",[])
        if r["decision"]=="identity_pending"]
    _pend_closure_ok=all(abs(r["closure_delta_m2"])<=1.0
                         for r in _pend_rows)
    _pend_audit=audit_pending_destinations(_pend_g,partitioned)
    detail_stats["identity_pending_output"].update({
        "final_kept_m2":round(_pend_kept,1),
        "ledger_rows_n":len(_pend_rows),
        "ledger_closure_ok":_pend_closure_ok,
        "destination_audit":_pend_audit})
    _guard_status={
      "syntax_status":"PASS",
      "identity_pending_output_status":(
          "PASS" if _pend_audit["status"].startswith("PASS")
          and _pend_closure_ok else "FAIL"),
      "ledger_uniqueness_status":(
          "PASS" if _led_sum.get("candidate_ids_unique")
          else "FAIL" if _led_sum else "NOT_VALIDATED"),
      "geometry_closure_status":("PASS" if abs(pstats.get(
          "final_geometry_overlap_raw_m2",999))<=0.5 else "FAIL"),
      "input_ortho_status":("PASS" if _oi_ref is not None
                            and getattr(_oi_ref,"ok",False)
                            else "NOT_VALIDATED"),
      "geometry_overlap_status":("PASS" if abs(
          pstats.get("final_geometry_overlap_m2",999))<=0.5
          else "FAIL"),
      "identity_ledger_status":("PASS" if veg_diag.get(
          "green_first_ledger_summary",{}).get(
          "max_abs_closure_delta_m2",999)<=1.0
          and veg_diag.get("green_first_ledger_summary",{}).get(
          "overclaim_rows_n",999)==0
          else "FAIL" if veg_diag.get(
          "green_first_ledger_summary") else "NOT_VALIDATED"),
      "guard410_status":("NOT_VALIDATED_NO_C3" if
          (detail_stats.get("item2") or {}).get("caliber")
          =="guard_not_applied_no_c3_data" else
          "TRIGGERED" if (detail_stats.get("item2") or {}).get(
              "veg_fight_in_m2",0)>0 else "NOT_TRIGGERED"),
      "fake_bed_status":("TRIGGERED" if (detail_stats.get(
          "item1") or {}).get("fake_bed_reflux_n",0)>0
          else "NOT_TRIGGERED"),
      "render_status":("NOT_RUN_SKIP_DRAW" if args.skip_draw
                       else "PENDING_RENDER_CHECK")}
    detail_stats["guard_status"]=_guard_status
    for _gk,_gv in _guard_status.items():
        if _gv in ("FAIL","NOT_VALIDATED","NOT_VALIDATED_NO_C3"):
            tech_reasons.append(f"{_gk}={_gv}")
    gate_technical="FAIL" if tech_reasons else "PASS"
    gate_identity="FAIL" if ident_reasons else "PASS"
    reasons=tech_reasons+ident_reasons
    gate="FAIL" if reasons else "PASS"
    if gate == "PASS" and provisional > 0:
        gate = "PASS_WITH_WARNING"
        reasons.append("provisional405 全部未确认（淡蓝）")
    # 件3：无覆盖守卫 + 五账闭合最小口径（终局几何）
    if 3 in ITEMS:
        _sum_kinds = sum(p.area for _k, p in partitioned)  # 未舍入
        _union_all = unary_union([p for _k,p in partitioned]).area if partitioned else 0.0
        _accounts = {
            "green": round(true_green,1),
            "pending_pale": round(undecided,1),
            "olive520": round(sum(ka.get(k,0) for k in OLIVE520),1),
            "paved_building": round(ka.get("paved",0)+ka.get("paved_trees",0)+building_area,1),
            "other_claimed": round(_sum_kinds-true_green-undecided
                -sum(ka.get(k,0) for k in OLIVE520)-ka.get("paved",0)-ka.get("paved_trees",0),1),
            "no_identity": metrics["no_identity_m2"]}
        detail_stats["item3"] = {
            "overlap_sum_minus_union_m2": round(_sum_kinds-_union_all,3),
            "overlap_exact_repair_removed_m2": pstats.get("overlap_repair_removed_m2"),
            "overlap_note": "batch unary_union面积非精确(A档105.28为假阳性:逐对交集0/增量并集=sum);守卫用互斥修复遍实测移除量",
            "green_ground_overlap_m2": round(overlap_m2,3),
            "five_accounts": _accounts,
            "frame_closure_delta_m2": round(
                _union_all + (frame_area - _union_all) - frame_area, 3),
            "unclaimed_m2": round(frame_area - _union_all, 1),
            "note": "分区互斥由构造保证并实测sum-union；五账最小口径"}
        if abs(_sum_kinds-_union_all) > 0.5:
            gate="FAIL"; gate_technical="FAIL"; tech_reasons.append("final_overlap>0.5m2"); reasons.append("final_overlap>0.5m2")
    if 7 in ITEMS and "item7" in detail_stats:
        _park_final = unary_union([p for k,p in partitioned if k=="park"]) \
            if any(k=="park" for k,_ in partitioned) else None
        _lawn_src = [f["geom"] for f in faces if f["source"]=="ortho_identity" and f["kind"]=="park"]
        _lawn_u = unary_union(_lawn_src) if _lawn_src else None
        if _park_final is not None:
            _ev = _park_final.intersection(_lawn_u).area if _lawn_u else 0.0
            detail_stats["item7"].update({
                "park_yellow_final_m2": round(_park_final.area,1),
                "park_yellow_evidence_m2": round(_ev,1),
                "park_yellow_default_m2": round(_park_final.area-_ev,1)})
            # 默认黄具名依据：正射1m格类别构成（草坪/林地不共用扩区；
            # VEGD=冠层读数不作草坪证据，LAWN格=证据被最小面/滤波漏掉）
            try:
                _default_g=unary_union(_polys(_park_final.difference(_lawn_u))) if _lawn_u else unary_union(_polys(_park_final))
                if _oi_ref is not None and getattr(_oi_ref,"ok",False):
                    _mask=_oi_ref._xy_to_grid_rc([_default_g])
                    _names={0:"UNK",1:"PAVED",2:"LAWN",3:"VEGD_canopy",4:"SOIL",5:"WATER"}
                    _comp={}
                    for _c,_n in _names.items():
                        _comp[_n]=int((_mask & (_oi_ref.cls==_c)).sum())
                    _tot=sum(_comp.values()) or 1
                    detail_stats["item7"]["park_default_ortho_cls_cells"]=_comp
                    detail_stats["item7"]["park_default_ortho_cls_share"]={
                        k:round(v/_tot,4) for k,v in _comp.items()}
                    detail_stats["item7"]["park_default_basis_note"]=(
                      "默认黄非证据草坪: VEGD为冠层读数/SOIL裸土/PAVED/UNK均不作401证据; "
                      "LAWN格份额=正射草坪证据被最小面25m2/众数滤波漏掉的上限; "
                      "其余为park容器默认(开阔地默认黄裁定),具名登记不冒充证据")
            except Exception as _e7:
                detail_stats["item7"]["park_default_cls_error"]=str(_e7)
    metrics["olive520_m2"] = round(sum(ka.get(k,0) for k in OLIVE520),1)
    print(f"gate={gate} {reasons} metrics={metrics}")

    if os.environ.get("ORIMAP_DUMP_DIAG"):
        import pickle as _pk2
        _diag = {
          "partitioned": [(k, p.wkb) for k, p in partitioned],
          "areas": [(k, p.wkb) for k, p in areas],
          "buildings": [b.wkb for b in buildings],
          "residential_container": [p.wkb for p in residential_container],
          "roads": roads, "road_meta": org_meta.get("road_meta"),
          "frame_wkb": frame.wkb,
          "extra_wkb": _extra_g.wkb if _extra_g is not None else None,
          "verified_wkb": _extra_v.wkb if _extra_v is not None else None,
          "rejected_wkb": (veg_diag.get("_extra_rejected_geom").wkb
                           if veg_diag.get("_extra_rejected_geom") is not None else None),
          "support_wkb": (veg_diag.get("_support_geom").wkb
                          if veg_diag.get("_support_geom") is not None else None),
          "faces": [(f["kind"], f["source"], f["evidence"], f["geom"].wkb) for f in faces],
          "gf_candidates": [(r["candidate_id"], r["decision"], g.wkb)
                            for r, g in zip(
                                veg_diag.get("green_first_transition_ledger", []),
                                _gf_geoms_all)],
        }
        if _oi_ref is not None and getattr(_oi_ref, "ok", False):
            _diag["ortho_cls"] = _oi_ref.cls
            _diag["ortho_EX"] = _oi_ref.EX
            _diag["ortho_EY"] = _oi_ref.EY
        with open(os.path.join(args.out, "diag.pkl"), "wb") as _f:
            _pk2.dump(_diag, _f)
    for _kk in ("_extra_rejected_geom", "_support_geom", "_zone_before_hard_geom"):
        veg_diag.pop(_kk, None)
    # ---- 6. 绘制（复用旧符号/版式） ----
    slug = args.name.lower().replace(" ", "-")
    out_base = os.path.join(args.out, f"orienteering-{slug}-s{args.seed}")
    subtitle = (f"Generator {VERSION} · gate {gate} · "
                f"undecided {metrics['undecided_share']:.1%} · "
                f"confirmed405 0")
    om.ENGINE_VERSION = args.footer_version  # 页脚版本参数化
    if args.skip_draw:
        print("skip-draw: 对照实验不绘制")
    else:
      om.draw_map(out_base, args.name, subtitle, proj, half_w, half_h,
                  args.scale, partitioned, buildings, roads,
                  waters_line, barriers, elev, 5, None, [], 0, 0,
                  points, "sprint", railways=railways,
                  powerlines=powerlines, cliffs=cliffs,
                  bridges=bridges, peaks=peaks,
                  elev_source=elev_source, oob=oob,
                  aerialways=aerialways, decl_deg=decl,
                  labels=org_meta.get("labels", ()), road_plans=road_plans )
    mark("draw_map")
    # P1 渲染像素覆盖检查：按 draw_map 版式变换采样终局
    # 绿/淡蓝/520 内缩面中心像素，查错色覆盖份额。
    _render_check={"status":"NOT_RUN_SKIP_DRAW"}
    if not args.skip_draw:
        try:
            from PIL import Image as _Im
            import numpy as _np2
            from shapely.geometry import Point as _Pt2
            _png=out_base+".png"; _im=_Im.open(_png).convert("RGB")
            _W,_H=_im.size; _px=_np2.asarray(_im).astype(int)
            _map_w=2*half_w*1000.0/args.scale
            _map_h=2*half_h*1000.0/args.scale
            _fig_w=8+_map_w+6; _fig_h=13+_map_h+17+5
            def _sample(kinds):
                _u=unary_union([q for k,q in partitioned
                                if k in kinds]) if any(
                    k in kinds for k,_ in partitioned) else None
                if _u is None: return []
                _u=_u.buffer(-2.0)
                if _u.is_empty: return []
                _cols=[]
                _xs=_np2.arange(-half_w+5,half_w,10.0)
                _ys=_np2.arange(-half_h+5,half_h,10.0)
                for _y in _ys:
                    for _x in _xs:
                        if _u.contains(_Pt2(_x,_y)):
                            _fx=(8+(_x+half_w)*1000.0/args.scale)/_fig_w
                            _fy=(13+(_y+half_h)*1000.0/args.scale)/_fig_h
                            _ix=min(_W-1,max(0,int(_fx*_W)))
                            _iy=min(_H-1,max(0,int((1-_fy)*_H)))
                            _cols.append(tuple(_px[_iy,_ix]))
                return _cols
            def _near(c,hexs,tol=40):
                t=tuple(int(hexs[i:i+2],16) for i in (1,3,5))
                return all(abs(int(c[i])-t[i])<=tol for i in range(3))
            _checks={}
            for _name,_kinds,_bad in [
                ("green",GREEN_KINDS,("#CFE8F7","#9BB906")),
                ("paleblue",("veg_pending","forest_provisional"),
                 ("#60CD40","#12AA22","#9BB906")),
                ("olive520",("garden",),("#CFE8F7","#60CD40"))]:
                _cols=_sample(_kinds)
                _badn=sum(1 for c in _cols
                          if any(_near(c,b) for b in _bad))
                _checks[_name]={"samples_n":len(_cols),
                    "wrong_color_n":_badn,
                    "wrong_color_share":round(_badn/len(_cols),4)
                        if _cols else None}
            _alarm=any(v["wrong_color_share"] is not None
                       and v["wrong_color_share"]>0.20
                       for v in _checks.values())
            _no_sample=any(v["samples_n"]==0
                           for v in _checks.values())
            _render_check={"status":("FAIL" if _alarm else
                "NOT_VALIDATED" if _no_sample else "PASS"),
                "method":"10m grid samples in 2m-eroded final faces, PNG palette wrong-color share>0.20 alarm; roads/contours overlay counted in share",
                "checks":_checks,"png_size":[_W,_H]}
        except Exception as _er2:
            _render_check={"status":"NOT_VALIDATED",
                           "error":str(_er2)}
    detail_stats["render_pixel_check"]=_render_check
    if "guard_status" in detail_stats:
        detail_stats["guard_status"]["render_status"]=_render_check["status"]
        if _render_check["status"] in ("FAIL","NOT_VALIDATED",
                                        "NOT_RUN_SKIP_DRAW"):
            tech_reasons.append(
                f"render_status={_render_check['status']}")
            gate_technical="FAIL"
            if gate!="FAIL":
                gate="FAIL"; reasons.append("render_check")

    run = {
        "version": VERSION,
        "name": args.name, "lat": args.lat, "lon": args.lon,
        "extent_w": args.extent_w, "extent_h": args.extent_h,
        "scale": args.scale, "seed": args.seed,
        "declination": decl, "elev_source": elev_source,
        "veg_note": veg_note,
        "timing_marks_s": marks,
        "total_seconds": round(time.time() - t0, 1),
        "partition": {k: v for k, v in pstats.items()
                      if k != "face_ledger"},
        "face_ledger_n": len(pstats["face_ledger"]),
        "gate_diagnosis": gate_diag,
        "road_diagnosis": road_diag,
        "veg_diagnosis": veg_diag,
        "evidence_gate": gate_stats,
        "detail_items": detail_stats,
        "literature_gate": lit_stats,
        "green_ground_overlap_m2": round(overlap_m2, 3),
        "metrics": metrics,
        "delivery_gate": {"status": gate, "reasons": reasons,
                          "technical_status": gate_technical,
                          "technical_reasons": tech_reasons,
                          "identity_status": gate_identity,
                          "identity_reasons": ident_reasons},
        "extra_mode": args.extra_mode,
        "outputs": ([] if args.skip_draw else [out_base + ".png", out_base + ".pdf"]),
    }
    with open(out_base + "-face-ledger.json", "w") as f:
        json.dump(pstats["face_ledger"], f, ensure_ascii=False, indent=1)
    with open(out_base + "-run.json", "w") as f:
        json.dump(run, f, ensure_ascii=False, indent=1)
    print(f"DONE total {run['total_seconds']}s gate {gate}")
    print(out_base + ".png")


if __name__ == "__main__":
    main()
