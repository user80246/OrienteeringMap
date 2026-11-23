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

环境变量：
  ORIMAP_GOV_SABOTAGE=swap_meta|drop_meta|drop_break_key
      仅供治理验收的破坏性自检（默认关）。
"""

import hashlib
import json
import os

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
    只刷新 _fp。返回新打 ID 的条数。"""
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


def _centroid_str(p):
    try:
        c = p.centroid
        return f"({c.x:+.0f},{c.y:+.0f})"
    except Exception:
        return "(?)"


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

PROC_STATES = ("changed", "nochange", "off", "missing-dep",
               "failed", "degraded", "not-run")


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

    def __init__(self):
        self.snaps = []          # [(stage, {key: rec})]
        self.derived = []        # 派生变更记录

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
    global CHANGES, PROCS, TRACE
    CHANGES = ChangeLog()
    PROCS = ProcRegistry()
    TRACE = StageTrace()


def sabotage_mode():
    return os.environ.get("ORIMAP_GOV_SABOTAGE", "")
