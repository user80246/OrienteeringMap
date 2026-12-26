# -*- coding: utf-8 -*-
"""引擎结构治理（v6.56，B 路线第一轮）。

针对的历史故障模式：阶段间交接出错而图照样出——
areas/area_meta 位置对齐假设（zip 静默截断/同名覆写）、
显示宽度反驱物理判据、配置缺键工序无声停摆、数据文件
漏包静默降级、末端工序误伤无探针对象。本模块提供四件
常设能力（与制图行为无关，纯治理）：

G1 对象与元数据同行：organise() 出口给每条 area_meta
   打稳定 ID（_fid）＋几何指纹（_fp）；交接点 validate_pairs
   校验——计数不符、顺序错位（同数异序）、元数据缺失都
   在首次交接处报错并定位到对象。合法改形后须 restamp。
   v6.66 补齐消费端守关（zip 对齐审计）：一切 areas/
   area_meta（及同型 roads/road_meta）配对消费只许经
   paired() 一个入口，追加只许经 append_pair()——裸
   zip 静默截断尾面（v6.48/v6.49 DTM 平面被埋的根因）
   不得在任何消费点重演。契约分两型：strict 两表等长；
   prefix 元数据只覆盖源面前缀（forest 口径，尾面无
   meta 是明示语义、不是截断），prefix 下 meta 长于
   areas 仍是破裂。两种契约都查换位（meta 的 _fp 在
   别位出现＝同数异序）；单纯指纹不符不判（合法改形
   未 restamp 与切分复制 meta 都属此列，由 validate_*
   在交接点裁决）。
G2 工序声明＋变更记录：路廊类工序声明宽度来源/几何层/
   可切 kind，每次切除留变更记录（对象、面积、依据、
   与铺装/路廊的重叠分解）入 ChangeLog。
G3 工序状态登记：每道关键工序登记状态（changed /
   nochange / off / missing-dep / failed / degraded），
   汇总打印并写入导出目录 governance-trace.json；
   必需依赖缺席由调用方据登记响亮失败。
G4 阶段追溯：organise/身份后/终局切除后/导出四个时点
   留对象摘要快照，阶段间 diff 生成派生变更记录
   （消失/新生/改形＋重叠谱系），消失对象可反查首个
   改动它的阶段，无需逐轮手写探针。
G5 退化缝/点接触叶瓣普查（v6.66 item2b，P679-B 离线
   重放登记的错误类）：organise 差分可产出外环含长直线
   退化缝、叶瓣仅靠点接触/发丝走廊与主体相连的硬面；
   后续带差分切断另一端连接即分裂、守关暂停，有据
   修正落不了图，且此前全程无任何公告。几何修法
   （organise 不产缝叶瓣/桥接 union 容错）另批定案；
   本批只编码检测＋公告：stamp_pairs 交接点＋builtfix
   母面消费点（入口与 3b 带差分应用前；缝母面常在最
   后一次 stamp 之后才组装成形，只挂 stamp 会漏检，
   v6.66 验收实证）对新出现的硬面几何逐面普查（指纹
   去重、每种几何只查一次），检出
   具名打印计数与位置，不改几何、不改输出、不放宽
   任何守关。判据与阈值见 seam_findings。

环境变量：
  ORIMAP_GOV_SABOTAGE=swap_meta|drop_meta|drop_break_key
      仅供治理验收的破坏性自检（默认关）。
"""

import hashlib
import json
import os

import kind_sets as _ks  # kind 集合单一来源（2026-12-26）

# ---------------- G1：对象身份 ----------------


class HandOffError(RuntimeError):
    """交接校验失败：消息含阶段名与定位信息。"""


def geom_fp(geom):
    """几何指纹：WKB 的 sha1 前 12 位（空几何返回常量）。"""
    if geom is None:
        return "none"
    try:
        return hashlib.sha1(geom.wkb).hexdigest()[:12]
    except Exception:
        return "unhashable"


def stamp_pairs(areas, metas, prefix="org"):
    """给平行 (areas, metas) 打稳定 ID 与几何指纹。

    已有 _fid 的 dict 保留原 ID（同一对象跨阶段存活），
    只刷新 _fp。返回新打 ID 的条数。

    v6.66：打标前先过配对守关（prefix 契约——forest
    口径下 meta 只覆盖前缀、尾面不打标是明示语义）。
    此前裸 zip 有两重静默：meta 长于 areas 时尾部 meta
    无声丢弃；顺序已错位时刷新 _fp 把错位合法化、抹掉
    证据。现两者都在打标前具名报错（换位）或拒绝
    （meta 过长），不许 stamp 洗白错位。"""
    check_pairing(areas, metas, f"stamp_pairs[{prefix}]",
                  contract="prefix")
    # G5：交接点即普查点——organise 出口在此首调，之后
    # 每道改形工序 restamp 都经此；新几何在此被检出并
    # 公告，早于 builtfix 带差分消费母面。只公告不改形。
    census_seams(areas, f"stamp_pairs[{prefix}]")
    n_new = 0
    for i, ((k, p), m) in enumerate(zip(areas, metas)):
        if not isinstance(m, dict):
            continue
        if "_fid" not in m:
            m["_fid"] = f"{prefix}-{i:05d}"
            n_new += 1
        m["_fp"] = geom_fp(p)
        m["_kind"] = k
    return n_new


def restamp_pairs(areas, metas):
    """合法改形/重组后刷新指纹（保留 _fid）；新 dict 补 ID。"""
    return stamp_pairs(areas, metas, prefix="rs")


def validate_pairs(areas, metas, stage):
    """交接校验：areas 与 area_meta 的平行契约。

    meta 为 None 是合法占位（organise 对无证据面追加
    None，消费方以 `meta or {}` 读取）——None 条目以
    位置自洽，不参与指纹校验；dict 条目必须带 _fid/_fp：
    - 计数不符 → HandOffError（指出哪一侧多出、尾部索引）；
    - dict 条目缺 _fid/_fp → HandOffError（定位索引）；
    - dict 条目指纹与现位几何不符：指纹在别位出现＝
      换位（同数异序），定位对象 fid 与两处索引；指纹
      nowhere＝改形未 restamp 或对象丢失，定位 fid。
    通过返回 True。"""
    if len(areas) != len(metas):
        longer = "areas" if len(areas) > len(metas) else "metas"
        lo, hi = min(len(areas), len(metas)), max(len(areas),
                                                  len(metas))
        raise HandOffError(
            f"[治理 G1] 交接失败 @ {stage}：areas {len(areas)} "
            f"条 vs area_meta {len(metas)} 条，{longer} 侧多出 "
            f"{hi - lo} 条（索引 {lo}..{hi - 1} 无配对）——"
            f"平行契约破裂，拒绝静默截断")
    geom_fps = [geom_fp(p) for _k, p in areas]
    for i, m in enumerate(metas):
        if m is None:
            continue
        if not isinstance(m, dict) or "_fid" not in m \
                or "_fp" not in m:
            raise HandOffError(
                f"[治理 G1] 交接失败 @ {stage}：第 {i} 条 "
                f"area_meta 缺稳定 ID/指纹（对象 kind="
                f"{areas[i][0]}，质心 "
                f"{_centroid_str(areas[i][1])}）——元数据缺失")
        if m["_fp"] == geom_fps[i]:
            continue
        if m["_fp"] in geom_fps:
            j = geom_fps.index(m["_fp"])
            raise HandOffError(
                f"[治理 G1] 交接失败 @ {stage}：元数据换位"
                f"（同数异序）：对象 {m['_fid']} 的几何现位于"
                f"索引 {j}，元数据却在索引 {i}（kind="
                f"{areas[i][0]}，质心 "
                f"{_centroid_str(areas[i][1])}）")
        raise HandOffError(
            f"[治理 G1] 交接失败 @ {stage}：对象 {m['_fid']}"
            f"（kind={areas[i][0]}，质心 "
            f"{_centroid_str(areas[i][1])}）的几何指纹已不"
            f"存在——改形未 restamp 或对象已丢失")
    return True


def validate_prefix(areas, metas, stage):
    """前缀契约校验（forest 口径）：area_meta 只随 organise
    源面，前缀之后的面无 meta（zip 消费方自然截断到前缀）。
    契约内容：meta 不得长于 areas；前缀内每条 dict meta
    的 _fp 必须对应同位几何——错位/丢失在此定位报错。
    返回覆盖率 len(metas)/len(areas)。"""
    if len(metas) > len(areas):
        raise HandOffError(
            f"[治理 G1] 交接失败 @ {stage}：area_meta "
            f"{len(metas)} 条长于 areas {len(areas)} 条——"
            f"前缀契约破裂")
    geom_fps = [geom_fp(p) for _k, p in areas]
    for i, m in enumerate(metas):
        if not isinstance(m, dict) or "_fp" not in m:
            continue
        if m["_fp"] == geom_fps[i]:
            continue
        if m["_fp"] in geom_fps:
            j = geom_fps.index(m["_fp"])
            raise HandOffError(
                f"[治理 G1] 交接失败 @ {stage}：对象 "
                f"{m.get('_fid')} 的元数据被换位——其几何现"
                f"位于索引 {j}，元数据却在索引 {i}（kind="
                f"{areas[i][0]}，质心 "
                f"{_centroid_str(areas[i][1])}）")
        raise HandOffError(
            f"[治理 G1] 交接失败 @ {stage}：对象 "
            f"{m.get('_fid')}（kind={areas[i][0]}，质心 "
            f"{_centroid_str(areas[i][1])}）的几何指纹已不"
            f"存在——对象被改形未 restamp 或已丢失")
    return (len(metas) / len(areas)) if areas else 1.0


def validate_counts(areas, metas, stage):
    """仅计数契约（合法改形点用）：平行两侧计数不符即报错。"""
    if len(areas) != len(metas):
        raise HandOffError(
            f"[治理 G1] 交接失败 @ {stage}：areas {len(areas)} "
            f"条 vs area_meta {len(metas)} 条——平行契约破裂")
    return True


def validate_carried(areas, metas, stage):
    """工序返回后的携带校验：带 _fid 的旧条目，其 _fp 必须
    仍对应现位几何——被换位（指纹在别位出现）或对象丢失
    （指纹 nowhere）都在此定位报错；无 _fid 的新条目豁免
    （由调用方随后 stamp_pairs 补标）。计数不符同样报错。"""
    if len(areas) != len(metas):
        raise HandOffError(
            f"[治理 G1] 交接失败 @ {stage}：areas {len(areas)} "
            f"条 vs area_meta {len(metas)} 条——平行契约破裂")
    geom_fps = [geom_fp(p) for _k, p in areas]
    from collections import Counter
    have = Counter(geom_fps)
    for i, m in enumerate(metas):
        if not isinstance(m, dict) or "_fp" not in m:
            continue
        if m["_fp"] == geom_fps[i]:
            continue
        if have.get(m["_fp"], 0) > 0:
            j = geom_fps.index(m["_fp"])
            raise HandOffError(
                f"[治理 G1] 交接失败 @ {stage}：对象 "
                f"{m.get('_fid')} 的元数据被换位——其几何现位于"
                f"索引 {j}，元数据却在索引 {i}（kind="
                f"{areas[i][0]}，质心 "
                f"{_centroid_str(areas[i][1])}）")
        raise HandOffError(
            f"[治理 G1] 交接失败 @ {stage}：对象 "
            f"{m.get('_fid')}（kind={areas[i][0]}，质心 "
            f"{_centroid_str(areas[i][1])}）的几何指纹已不存在"
            f"——对象被改形未 restamp 或已丢失")
    return True


# ---------------- G1 消费端守关（v6.66 zip 对齐审计）----------------
#
# 背景：validate_* 只守交接点；交接点之间的消费代码若裸
# zip(areas, area_meta)，两表一旦失同步（某工序只重建
# areas、或只追加一侧），zip 按短表静默截断——尾部追加
# 面无声消失（v6.48/v6.49 DTM 平面/绿岛未落图真根），
# 同数异序则证据整体错位且无任何报错。审计（v6.66
# item1）逐处核对全部配对消费点后定规：配对消费只许经
# paired()、配对追加只许经 append_pair()，一个入口、
# 处处同法；新工序照套即不可能重犯静默截断。


def _replay_mode():
    """v6.55 行为保持回放（ORIMAP_GOV_META_SYNC=0）：住宅
    取消三块保持旧口径、平行契约已知失同步。回放的用途
    是逐字复现旧行为，故守关在此模式只具名公告、不改
    消费结果（截断照旧发生但不再静默）；正常模式一律
    报错。回放模式本身在 main 消费前已有公告。"""
    return os.environ.get("ORIMAP_GOV_META_SYNC", "1") == "0"


def check_pairing(areas, metas, stage, contract="strict"):
    """配对契约校验（消费/追加/重建前的统一入口）。

    contract="strict"：两表必须等长，计数不符即
    HandOffError（指出哪侧多出、尾部无配对索引）。
    contract="prefix"：meta 只覆盖 areas 前缀（forest
    口径明示语义），meta 短于 areas 合法；meta 长于
    areas 仍是破裂（多出的 meta 无面可配，裸 zip 会
    静默丢弃）。
    两契约都查换位：dict meta 带 _fp 且其几何指纹在
    别位出现＝同数异序，定位 fid 与两处索引。指纹单纯
    不符（别位也不存在）不判——合法改形未 restamp、
    切分复制母 meta 都是此形，归 validate_* 交接裁决，
    消费端不误杀。无 _fp 的新 meta 不参与换位查（尚
    未打标，无身份可核；计数契约仍管它）。
    通过返回 True；回放模式下破裂只公告、返回 False。"""
    if contract not in ("strict", "prefix"):
        raise ValueError(f"未知配对契约 {contract!r}")
    problems = []
    if contract == "strict" and len(areas) != len(metas):
        longer = "areas" if len(areas) > len(metas) else "metas"
        lo, hi = min(len(areas), len(metas)), max(len(areas),
                                                  len(metas))
        problems.append(
            f"areas {len(areas)} 条 vs area_meta {len(metas)} "
            f"条，{longer} 侧多出 {hi - lo} 条（索引 "
            f"{lo}..{hi - 1} 无配对）——平行契约破裂，"
            f"拒绝静默截断")
    elif contract == "prefix" and len(metas) > len(areas):
        problems.append(
            f"area_meta {len(metas)} 条长于 areas "
            f"{len(areas)} 条——前缀契约破裂，多出的 "
            f"{len(metas) - len(areas)} 条 meta 无面可配")
    if not problems:
        geom_fps = [geom_fp(p) for _k, p in areas]
        fp_at = {}
        for j, fp in enumerate(geom_fps):
            fp_at.setdefault(fp, j)
        for i, m in enumerate(metas):
            if not isinstance(m, dict) or "_fp" not in m:
                continue
            if m["_fp"] == geom_fps[i]:
                continue
            j = fp_at.get(m["_fp"])
            if j is not None:
                problems.append(
                    f"元数据换位（同数异序）：对象 "
                    f"{m.get('_fid')} 的几何现位于索引 {j}，"
                    f"元数据却在索引 {i}（kind="
                    f"{areas[i][0]}，质心 "
                    f"{_centroid_str(areas[i][1])}）")
                break
    if problems:
        msg = (f"[治理 G1] 配对校验失败 @ {stage}："
               + "；".join(problems))
        if _replay_mode():
            print(f"  治理：⚠ 回放模式配对破裂（旧口径照旧"
                  f"消费、仅公告）：{msg}")
            return False
        raise HandOffError(msg)
    return True


def paired(areas, metas, stage, contract="strict"):
    """配对消费的唯一入口：校验后逐对产出 ((kind, poly),
    meta)。替代一切裸 zip(areas, area_meta)。

    strict 下两表不等长在消费前报错，尾面不可能被静默
    截断；prefix 下只产出前缀对（尾面无 meta 是明示
    语义，调用方须在 stage 名或注释里写明为何是
    prefix），meta 过长或换位仍报错。"""
    check_pairing(areas, metas, stage, contract=contract)
    yield from zip(areas, metas)


def append_pair(areas, metas, face, meta, stage):
    """配对追加的唯一入口：新面与其 meta 同步追加，
    返回 (areas, metas) 新表（不就地改入参）。

    输入 strict 时等同两表各追加一条。输入 prefix
    （meta 短于 areas）时先以 None 占位补齐 meta 到
    areas 长度再追加并公告补齐条数——此前各工序在
    prefix 下「两表各追加一条」会把新 meta 错配到
    前缀后的第一个旧面上、新面反而无 meta（forest_
    builtup 派生面即此形），且 validate_prefix 因新
    meta 未打标而放行、stamp 随即把错配合法化。补齐
    后两表恢复 strict，None 占位是既有合法语义
    （organise 无证据面同此，消费方以 meta or {} 读）。
    meta 长于 areas 是破裂，报错不追加。"""
    if len(metas) > len(areas):
        msg = (f"[治理 G1] 配对追加失败 @ {stage}："
               f"area_meta {len(metas)} 条长于 areas "
               f"{len(areas)} 条——前缀契约已破裂，"
               f"拒绝追加")
        if _replay_mode():
            print(f"  治理：⚠ 回放模式配对破裂（旧口径照旧"
                  f"追加、仅公告）：{msg}")
            return list(areas) + [face], list(metas) + [meta]
        raise HandOffError(msg)
    pad = len(areas) - len(metas)
    if pad:
        print(f"  治理 G1：{stage} 追加前 area_meta 覆盖 "
              f"{len(metas)}/{len(areas)} 面（前缀口径），"
              f"以 None 占位补齐 {pad} 条后同步追加——"
              f"新 meta 与新面同位，不错配旧面")
        metas = list(metas) + [None] * pad
    return list(areas) + [face], list(metas) + [meta]


def _centroid_str(p):
    try:
        c = p.centroid
        return f"({c.x:+.0f},{c.y:+.0f})"
    except Exception:
        return "(?)"


# ---------------- G5：退化缝/点接触叶瓣普查 ----------------
#
# 错误类（P679-B 离线重放，v6.66 item2）：母面外环含
# 88.90 m 直线退化缝，缝侧 160.94 m² 叶瓣与主体只有
# 点接触＋发丝缝贴合；有据 cut 切断另一端连接后叶瓣
# 分裂、带守关正确暂停，但缺陷在 organise 产出时无声
# 无息，直到终局才以「修正落不了图」的形式暴露。已
# 纠正错误类须编码为通用守关（Lijian 2026-12-14）；
# 几何修法另批，本批检测＋公告，静默即缺陷。
#
# 挂点：stamp_pairs 交接点＋builtfix 消费点（入口与
# 3b 带差分应用前，orienteering_map._builtfix_final_
# pass）。v6.66 验收实证只挂 stamp 不够：缝母面在最后
# 一次 stamp 之后才由后续综合工序（铺装系统终局并集
# 等）组装成形，stamp 点看不见、QE 全程无公告。普查
# 必须挂在消费母面的工序入口；指纹去重保证多挂点不
# 重复公告。
# 范围：硬面 kind（与 orienteering_map._BF_HARD 同表，
# 改一处须同步另一处）——带 union/difference 的母面
# 正是这一族，分裂守关也只对这一族暂停；植被面窄条
# 是常态且不经带差分，不在此普查以免公告淹没真信号。
#
# 三类判据（阈值皆几何原理、与地点无关）：
# (a) point-contact：面经 0.05 m 侵蚀后分裂为 ≥2 个
#     ≥1.0 m² 分量，或 MultiPolygon 两部件仅点/线接触
#     （交叠面积 0）。侵蚀 0.05 m ⇔ 连接走廊宽 <0.10 m
#     ——1:4000 图上 0.025 mm，远细于印刷线宽，不是
#     真实通道，只是拓扑巧合，亚厘米帧错位即断；
#     分量下限 1.0 m² 与带差分分裂守关的微叶门同值
#     （非主分量 ≥1.0 m² 即暂停），叶瓣小到守关不
#     暂停的量级不公告。
# (b) seam-strip：两条单段长直边（各 ≥15 m、近平行
#     夹角 ≤2.6°、投影重叠 ≥15 m）夹出宽 ≤3.0 m 的
#     面内窄条，且面面积 ≥2×条面积（叶瓣是较大主体
#     的一部分，不是整面本身就是窄条）。单段长直是
#     差分切边/退化缝的签名——自然窄走廊的边界是
#     短段链；15 m 在 1:4000 为 3.75 mm，短于此的
#     窄条是普通路径残段；3.0 m 窄于车道、属路径
#     尺度，此宽长条挂在主体上，根部一切即成叶瓣
#     分裂（P679-B 缝条宽 2.21 m、长 87.7 m）。
# (c) hairline-slit：同 (b) 的长直边对，但条带在面外
#     （边界自接近）且间距 ≤0.5 m——发丝缝把叶瓣与
#     主体隔开、仅靠端点相连；0.5 m 为 1:4000 图上
#     0.125 mm，细于一条印刷线，图上读作贴合、几何
#     上是断开。面外间距 >0.5 m 是真实凹口，不公告。
# 检出只公告（计数＋索引/kind/质心/缝段定位），不改
# 几何、不阻断、不放宽守关；处置归另批几何修法与
# 实勘登记。普查自身失败逐面公告、不静默吞。

_SEAM_HARD_KINDS = _ks.LEGACY_SEAM_HARD_KINDS
_SEAM_ERODE_M = 0.05
_SEAM_MIN_COMP_M2 = 1.0
_SEAM_MIN_SEG_M = 15.0
_SEAM_MIN_OVERLAP_M = 15.0
_SEAM_MAX_STRIP_W_M = 3.0
_SEAM_MAX_SLIT_W_M = 0.5
_SEAM_COS_MIN = 0.999        # 夹角 ≤2.6°：同源切边近精确平行
_SEAM_SEEN = set()           # 已普查几何指纹（每种几何只查一次）
_SEAM_UNAVAILABLE = False    # shapely 缺席只公告一次


def seam_findings(geom):
    """单面退化缝/点接触叶瓣检出（纯函数，不公告）。

    返回 findings 列表，每条 dict：type 为 point-contact
    / seam-strip / hairline-slit，附量测（分量面积或
    缝段环名+段号、重叠长、条宽）。无检出返回 []。
    几何无效/为空返回 []（无效几何归其他守关）。"""
    import math
    if geom is None or geom.is_empty or not geom.is_valid:
        return []
    parts = (list(geom.geoms)
             if geom.geom_type == "MultiPolygon" else [geom])
    parts = [p for p in parts
             if p.geom_type == "Polygon" and not p.is_empty]
    out = []
    # MultiPolygon 部件间点/线接触（交叠面积 0、距离 0）
    big = [p for p in parts if p.area >= _SEAM_MIN_COMP_M2]
    for i in range(len(big)):
        for j in range(i + 1, len(big)):
            if big[i].distance(big[j]) == 0.0 and \
                    big[i].intersection(big[j]).area == 0.0:
                out.append({
                    "type": "point-contact",
                    "components_m2": [round(big[i].area, 1),
                                      round(big[j].area, 1)],
                    "via": "multipolygon-parts-touch"})
    for part in parts:
        # (a) 发丝走廊：微侵蚀即分裂
        if part.area >= 2 * _SEAM_MIN_COMP_M2:
            eroded = part.buffer(-_SEAM_ERODE_M)
            comps = [g for g in
                     (list(eroded.geoms)
                      if eroded.geom_type == "MultiPolygon"
                      else [])
                     if g.area >= _SEAM_MIN_COMP_M2]
            if len(comps) >= 2:
                out.append({
                    "type": "point-contact",
                    "components_m2": sorted(
                        (round(g.area, 1) for g in comps),
                        reverse=True),
                    "via": f"erode-{_SEAM_ERODE_M}m-split"})
        # (b)/(c) 长直边对夹窄条/发丝缝
        segs = []
        rings = [("ext", part.exterior)] + [
            (f"hole{k}", r)
            for k, r in enumerate(part.interiors)]
        for rname, ring in rings:
            coords = list(ring.coords)
            for i in range(len(coords) - 1):
                seg_len = math.dist(coords[i], coords[i + 1])
                if seg_len >= _SEAM_MIN_SEG_M:
                    segs.append((rname, i, seg_len,
                                 coords[i], coords[i + 1]))
        if len(segs) < 2:
            continue
        from shapely.geometry import LineString, Point
        from shapely.ops import nearest_points
        for a in range(len(segs)):
            ra, ia, la, pa1, pa2 = segs[a]
            da = (pa2[0] - pa1[0], pa2[1] - pa1[1])
            for b in range(a + 1, len(segs)):
                rb, ib, lb, pb1, pb2 = segs[b]
                if ra == rb and abs(ia - ib) <= 1:
                    continue
                db = (pb2[0] - pb1[0], pb2[1] - pb1[1])
                if abs(da[0] * db[0] + da[1] * db[1]) \
                        / (la * lb) < _SEAM_COS_MIN:
                    continue
                sa = LineString([pa1, pa2])
                sb = LineString([pb1, pb2])
                width = sa.distance(sb)
                if width > _SEAM_MAX_STRIP_W_M:
                    continue
                ux, uy = da[0] / la, da[1] / la
                t1 = (pb1[0] - pa1[0]) * ux \
                    + (pb1[1] - pa1[1]) * uy
                t2 = (pb2[0] - pa1[0]) * ux \
                    + (pb2[1] - pa1[1]) * uy
                lo = max(0.0, min(t1, t2))
                hi = min(la, max(t1, t2))
                overlap = hi - lo
                if overlap < _SEAM_MIN_OVERLAP_M:
                    continue
                tm = (lo + hi) / 2
                mx, my = pa1[0] + ux * tm, pa1[1] + uy * tm
                q = nearest_points(Point(mx, my), sb)[1]
                mid = Point((mx + q.x) / 2, (my + q.y) / 2)
                if part.covers(mid):
                    if part.area < 2 * overlap * width:
                        continue    # 整面即窄条，非叶瓣
                    ftype = "seam-strip"
                else:
                    if width > _SEAM_MAX_SLIT_W_M:
                        continue    # 真实凹口，非发丝缝
                    ftype = "hairline-slit"
                out.append({
                    "type": ftype,
                    "seg_a": f"{ra}#{ia}",
                    "seg_b": f"{rb}#{ib}",
                    "overlap_m": round(overlap, 1),
                    "width_m": round(width, 2)})
    return out


def census_seams(areas, stage):
    """硬面退化缝普查（stamp_pairs 交接点＋builtfix
    母面消费点调用，见 G5 挂点注记）。

    只查本进程未见过的几何（指纹去重）；新检出逐面
    公告计数与位置并返回 [(idx, kind, findings)]，
    无新检出静默返回 []。不改几何、不阻断交接。"""
    global _SEAM_UNAVAILABLE
    hits = []
    for i, (kind, poly) in enumerate(areas):
        if kind not in _SEAM_HARD_KINDS or poly is None \
                or poly.is_empty:
            continue
        fp = geom_fp(poly)
        if fp in _SEAM_SEEN:
            continue
        _SEAM_SEEN.add(fp)
        try:
            found = seam_findings(poly)
        except ImportError as e:
            if not _SEAM_UNAVAILABLE:
                _SEAM_UNAVAILABLE = True
                print(f"  治理 G5：⚠ 退化缝普查不可用"
                      f"（{e}），本程硬面缝叶瓣未经普查"
                      f"——缺席公告，不静默降级")
            return hits
        except Exception as e:
            print(f"  治理 G5：⚠ 第 {i} 面（{kind}，质心 "
                  f"{_centroid_str(poly)}）退化缝普查失败"
                  f"（{e}），该面未经普查")
            continue
        if found:
            hits.append((i, kind, poly, found))
    if hits:
        print(f"  治理 G5：⚠ 退化缝/点接触叶瓣普查 @ {stage}"
              f"：新检出 {len(hits)} 面（只公告、不改几何；"
              f"此类面经带差分可分裂致守关暂停，几何修法"
              f"另批，处置登记实勘/残差）")
        for i, kind, poly, found in hits:
            desc = []
            for f in found:
                if f["type"] == "point-contact":
                    desc.append(
                        f"point-contact 分量"
                        f"{f['components_m2']} m²"
                        f"（{f['via']}）")
                else:
                    desc.append(
                        f"{f['type']} {f['seg_a']}↔{f['seg_b']}"
                        f" 长{f['overlap_m']} m"
                        f" 宽{f['width_m']} m")
            print(f"    第 {i} 面 {kind} 面积 "
                  f"{poly.area:.0f} m² 质心 "
                  f"{_centroid_str(poly)}："
                  + "；".join(desc))
    return [(i, kind, found) for i, kind, _p, found in hits]


# ---------------- G2：变更记录 ----------------


class ChangeLog:
    """全程变更记录：工序显式记录＋阶段 diff 派生记录。"""

    def __init__(self):
        self.records = []

    def add(self, process, kind, centroid, area_before,
            area_after, basis, stage=None, extra=None):
        rec = {
            "process": process,
            "stage": stage,
            "kind": kind,
            "centroid": [round(centroid[0], 1),
                         round(centroid[1], 1)]
            if centroid else None,
            "area_before": round(area_before, 1),
            "area_after": round(area_after, 1),
            "lost": round(area_before - area_after, 1),
            "basis": basis,
        }
        if extra:
            rec.update(extra)
        self.records.append(rec)
        return rec

    def dump(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"n": len(self.records),
                       "records": self.records}, f,
                      ensure_ascii=False, indent=1)


# ---------------- G3：工序状态登记 ----------------

# "skipped"＝工序按判据整段跳过且已公告（如判级链异地
# 整链跳过＋本地回退）：与 "off"（开关关停）、"not-run"
# （未轮到）分开记账。v6.66 验收实证：本表缺 "skipped"
# 时 ProcRegistry.set 的 assert 在回退判级之前抛出，
# 被外层判级 try 吞成「判级链跳过（skipped）」——回退
# 从未运行，日志却公告「启用本地回退判级」，交付门
# 随之误报 grading absent without fallback。登记表
# 缺状态不许杀死被登记的工序本身。
PROC_STATES = ("changed", "nochange", "off", "missing-dep",
               "failed", "degraded", "not-run", "skipped")


class ProcRegistry:
    def __init__(self):
        self.states = {}

    def set(self, name, state, detail=""):
        assert state in PROC_STATES, state
        self.states[name] = {"state": state, "detail": detail}

    def summary_lines(self):
        lines = ["  工序状态登记（治理 G3）："]
        for name, s in self.states.items():
            lines.append(f"    {name}：{s['state']}"
                         + (f"（{s['detail']}）"
                            if s["detail"] else ""))
        return lines


# ---------------- G4：阶段追溯 ----------------


class StageTrace:
    """阶段快照＋diff：对象以几何指纹为键（organise 后
    另记 _fid）；阶段间按重叠定谱系，生成派生变更。"""

    # 逐 kind 面积账重点 kind：阶段间丢失去向只对这些 kind
    # 做并集差集×覆盖类分解（501 铺装面丢失诊断 2026-12-24：
    # 面积和含重叠假象，必须并集口径＋去向矩阵才能逐工序
    # 定案；其余 kind 只记并集面积，控制账目成本）。
    # forest_unknown 2026-12-25 入列：文献门候选在门前
    # 工序被切除时须有去向账（UBC defer 6,371 m² 到门
    # 只剩 143.9 m²，此前 transition 无此 kind 不可见）。
    ACCOUNT_FOCUS_KINDS = _ks.PAVED_SYSTEM_KINDS + (
        "track", "garden",
        "flowerbed", "bed_lav", "planting_bed", "park", "open",
        "green_ground", "forest_unknown", "veg_pending",
        "forest_provisional",
        "garden_unconfirmed", "forest", "veg_slow", "veg_walk",
        "veg_fight", "water", "roof")

    def __init__(self):
        self.snaps = []          # [(stage, {key: rec})]
        self.derived = []        # 派生变更记录
        self.accounts = []       # 逐 kind 面积账（并集口径）
        self._account_unions = None  # 上一账各 kind 并集几何

    def snapshot(self, stage, areas, canopy=None):
        cur = {}
        for lst, src in ((areas, "areas"), (canopy, "canopy")):
            for k, p in (lst or []):
                if p is None or p.is_empty:
                    continue
                key = f"{src}:{geom_fp(p)}"
                cur[key] = {
                    "kind": k, "src": src, "area": round(p.area, 1),
                    "centroid": [round(p.centroid.x, 1),
                                 round(p.centroid.y, 1)],
                    "geom": p}
        if self.snaps:
            self._diff(self.snaps[-1], (stage, cur))
        self.snaps.append((stage, cur))
        return cur

    def _diff(self, prev, cur):
        pstage, pmap = prev
        cstage, cmap = cur
        gone = [k for k in pmap if k not in cmap]
        new = [k for k in cmap if k not in pmap]
        if not gone and not new:
            return
        try:
            from shapely.strtree import STRtree
            new_geoms = [cmap[k]["geom"] for k in new]
            tree = STRtree(new_geoms) if new_geoms else None
        except Exception:
            tree = None
        for k in gone:
            g = pmap[k]
            parent_note = ""
            lineage = []
            if tree is not None:
                try:
                    for gi in tree.query(g["geom"],
                                         predicate="intersects"):
                        nk = new[int(gi)]
                        inter = g["geom"].intersection(
                            cmap[nk]["geom"]).area
                        if inter >= 0.5 * min(g["area"],
                                              cmap[nk]["area"]):
                            lineage.append((nk, round(inter, 1)))
                except Exception:
                    lineage = []
            if lineage:
                parent_note = ("改形/拆分→新生对象 "
                               + ", ".join(
                                   f"{cmap[nk]['kind']}@{cmap[nk]['centroid']}"
                                   f"（交叠 {ia} m²）"
                                   for nk, ia in lineage[:3]))
            self.derived.append({
                "process": f"stage-diff:{pstage}->{cstage}",
                "stage": cstage,
                "kind": g["kind"],
                "centroid": g["centroid"],
                "area_before": g["area"],
                "area_after": 0.0,
                "lost": g["area"],
                "basis": "阶段间消失" + (f"；{parent_note}"
                                         if parent_note else
                                         "；无新生对象承接（整面移除）"),
            })
        for k in new:
            c = cmap[k]
            self.derived.append({
                "process": f"stage-diff:{pstage}->{cstage}",
                "stage": cstage,
                "kind": c["kind"],
                "centroid": c["centroid"],
                "area_before": 0.0,
                "area_after": c["area"],
                "lost": -c["area"],
                "basis": "阶段间新生对象",
            })

    def summary(self):
        out = []
        for stage, snap in self.snaps:
            from collections import Counter
            cnt = Counter()
            area = Counter()
            for rec in snap.values():
                cnt[rec["kind"]] += 1
                area[rec["kind"]] += rec["area"]
            out.append({
                "stage": stage,
                "n_objects": len(snap),
                "kinds": {k: {"n": cnt[k],
                              "area": round(area[k], 1)}
                          for k in sorted(cnt)}})
        return out

    def area_account(self, stage, areas, canopy=None,
                     frame_half=None):
        """逐 kind 面积账快照（并集口径）＋与上一账的丢失
        去向矩阵。纯账目、不改几何；任何失败只登记 error
        不拖垮生成。areas 与 canopy 合并记账（终局互斥
        划分同口径），kind 账含面数/面积和/并集面积三数，
        面积和与并集之差即同 kind 重叠量。重点 kind 的
        阶段间丢失（上一账并集 − 本账同 kind 并集）按本账
        各 kind 并集覆盖分解＋无覆盖（none）单列——铺装
        面被哪道工序改判/移除、去向哪类，一账可读。
        env ORIMAP_AREA_ACCOUNT_DUMP=<path> 时每账增量
        落盘 JSON（长跑中途可读，不必等导出）。"""
        try:
            from shapely.ops import unary_union as _uu_acc
            from shapely.geometry import Polygon as _Pg_acc, \
                box as _box_acc
            _frame = _box_acc(-frame_half[0], -frame_half[1],
                              frame_half[0], frame_half[1]) \
                if frame_half else None
            by_kind = {}
            for lst in (areas, canopy):
                for k, p in (lst or ()):
                    if p is None or p.is_empty:
                        continue
                    by_kind.setdefault(k, []).append(p)
            def _safe(op, a, b):
                # 账目运算不得因一面无效整账作废（判级面
                # 并集无效曾使 post_grading 后各账全失）。
                try:
                    return getattr(a, op)(b)
                except Exception:
                    try:
                        from shapely import make_valid, \
                            set_precision
                        return getattr(
                            set_precision(make_valid(a), 0.001),
                            op)(set_precision(
                                make_valid(b), 0.001))
                    except Exception:
                        return _Pg_acc()
            kinds = {}
            unions = {}
            for k in sorted(by_kind):
                ps = by_kind[k]
                try:
                    u = _uu_acc(ps)
                except Exception:
                    u = _uu_acc([p.buffer(0) for p in ps])
                if u is None or u.is_empty:
                    u = _Pg_acc()
                # 框内并集单列：面表几何不裁框，框外面积
                # 不得冒充图面面积（501 诊断口径教训）；
                # 阶段间去向矩阵以框内并集为准。
                uf = _safe("intersection", u, _frame) \
                    if _frame is not None else u
                unions[k] = uf
                kinds[k] = {
                    "n": len(ps),
                    "area_sum_m2": round(
                        sum(p.area for p in ps), 1),
                    "union_m2": round(u.area, 1),
                    "union_in_frame_m2": round(uf.area, 1)}
            rec = {"stage": stage, "kinds": kinds}
            prev = self._account_unions
            if prev:
                trans = {}
                for k in self.ACCOUNT_FOCUS_KINDS:
                    pu = prev.get(k)
                    if pu is None or pu.is_empty:
                        continue
                    cu = unions.get(k) or _Pg_acc()
                    lost = _safe("difference", pu, cu)
                    gained = _safe("difference", cu, pu)
                    if lost.area < 0.5 and gained.area < 0.5:
                        continue
                    entry = {
                        "union_before_m2": round(pu.area, 1),
                        "union_after_m2": round(cu.area, 1),
                        "lost_m2": round(lost.area, 1),
                        "gained_m2": round(gained.area, 1)}
                    if lost.area >= 0.5:
                        cover = {}
                        covered = []
                        _lb = lost.bounds
                        for ck in sorted(unions):
                            if ck == k:
                                continue
                            _cb = unions[ck].bounds
                            if not _cb or _cb[2] < _lb[0] \
                                    or _cb[0] > _lb[2] \
                                    or _cb[3] < _lb[1] \
                                    or _cb[1] > _lb[3]:
                                continue
                            ia = _safe("intersection", lost,
                                       unions[ck]).area
                            if ia >= 0.5:
                                cover[ck] = round(ia, 1)
                                covered.append(unions[ck])
                        entry["lost_covered_by_m2"] = dict(
                            sorted(cover.items(),
                                   key=lambda kv: -kv[1]))
                        entry["lost_uncovered_m2"] = round(
                            _safe("difference", lost,
                                  _uu_acc(covered)).area
                            if covered else lost.area, 1)
                        comps = [g for g in getattr(
                            lost, "geoms", [lost])
                            if g.geom_type in
                            ("Polygon", "MultiPolygon")
                            and g.area >= 100.0]
                        entry["lost_top_components"] = [
                            {"area_m2": round(g.area, 1),
                             "centroid": [
                                 round(g.centroid.x),
                                 round(g.centroid.y)]}
                            for g in sorted(
                                comps, key=lambda g: -g.area
                            )[:8]]
                    trans[k] = entry
                rec["transition_from_prev"] = trans
            self.accounts.append(rec)
            self._account_unions = unions
            dump = os.environ.get("ORIMAP_AREA_ACCOUNT_DUMP")
            if dump:
                with open(dump, "w", encoding="utf-8") as fh:
                    json.dump({"accounts": self.accounts},
                              fh, ensure_ascii=False, indent=1)
            return rec
        except Exception as exc:  # 账目失败不拖垮生成
            rec = {"stage": stage, "error": str(exc)}
            self.accounts.append(rec)
            dump = os.environ.get("ORIMAP_AREA_ACCOUNT_DUMP")
            if dump:
                try:
                    with open(dump, "w", encoding="utf-8") as fh:
                        json.dump({"accounts": self.accounts},
                                  fh, ensure_ascii=False,
                                  indent=1)
                except Exception:
                    pass
            return rec

    def first_change_of(self, kind, centroid, tol=30.0):
        """按 kind＋质心邻域反查首个改动该对象的派生记录。"""
        for rec in self.derived:
            if rec["kind"] != kind or not rec["centroid"]:
                continue
            dx = rec["centroid"][0] - centroid[0]
            dy = rec["centroid"][1] - centroid[1]
            if dx * dx + dy * dy <= tol * tol:
                return rec
        return None


# ---------------- 全程单例 ----------------

CHANGES = ChangeLog()
PROCS = ProcRegistry()
TRACE = StageTrace()


def reset():
    global CHANGES, PROCS, TRACE, _SEAM_UNAVAILABLE
    CHANGES = ChangeLog()
    PROCS = ProcRegistry()
    TRACE = StageTrace()
    _SEAM_SEEN.clear()
    _SEAM_UNAVAILABLE = False


def sabotage_mode():
    return os.environ.get("ORIMAP_GOV_SABOTAGE", "")
