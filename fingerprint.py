# -*- coding: utf-8 -*-
"""母面指纹（mother fingerprint）—— phase4 批丙，2026-12-03。

设计出处：GPT 一至三阶段审阅（issue5-gpt-phase123-review.md 第三节）
批准的「母面指纹通道」：fit 侧车携带其生成时母面的指纹，引擎在
面裁决应用（_builtfix_final_pass 3b）前重算候选指纹——一致才证明
守关面对的是原母面；不一致即暂停该 fit 待重建。指纹只做身份
证明，绝不参与放宽任何守关（质心窗 2.0 m／tie 窗 +0.25 m／副本
0.05 m／Hausdorff 2.5 m 一字不动）。

标准化规则（canonicalisation，全文）：
1. 坐标量化：每个顶点坐标按 0.01 m 取整（round(x, 2)），消除浮点
   末位抖动；量化后连续重复顶点删除，闭合点（首尾同点）去除。
2. 方向：按有向面积（shoelace）定方向——外环必须为 CCW（有向
   面积 >0），内环必须为 CW（有向面积 <0）；不符则反转顶点序。
3. 起点旋转：顶点序列旋转至字典序最小顶点（先比 x、后比 y）为
   起点，使同一环的不同起点写法得到同一规范序列。
4. canonical 文本：规范顶点序列逐点写为 "x,y"，x/y 均以
   f"{v:.2f}" 格式化，点间以 ";" 连接。
5. canonical_ring_hash = SHA-256(canonical 文本的 UTF-8 编码)。
6. geometry_hash = SHA-256(外环 canonical 文本 + "|" + 内环哈希
   排序后以 "," 拼接)——内环顺序无关、环数与每环几何全入哈希。
7. fingerprint_of(poly) 输入为 stage 帧 shapely Polygon（调用方
   负责帧转换），返回 {area, centroid, canonical_ring_hash,
   geometry_hash}：area 为量化前几何面积取 2 位小数，centroid
   为 [x, y] 各取 2 位小数。MultiPolygon 取面积最大分量（与
   b_build.build_fit 的母面主体口径一致），非多边形返回 None。

九字段 mother_fingerprint（侧车 fit 条目内）：
{mother_id, mother_kind, source_version, coordinate_frame:"stage",
 generation_stage:"builtfix_final_pass:3b", area, centroid,
 canonical_ring_hash, geometry_hash}；mother_id 内容寻址
 f"{mother_kind}:{canonical_ring_hash[:12]}"，同几何同 id、跨代
 稳定。管线种子钉死确定性（同输入同 organise 态、已多代验证
 字节稳定）是严格哈希相等可行的前提。
"""
import hashlib

from shapely.geometry import Polygon


def _signed_area(pts):
    s = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return 0.5 * s


def canonical_ring(ring, is_hole=False):
    """ring: [(x, y), ...]（可含闭合重复点）→ 规范顶点序列
    [(x, y), ...]（不含闭合点）。规则见模块头注 1–3。"""
    pts = []
    for x, y in ring:
        p = (round(float(x), 2), round(float(y), 2))
        if not pts or pts[-1] != p:
            pts.append(p)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    if len(pts) < 3:
        return pts
    a = _signed_area(pts)
    # 外环 CCW（a>0）、内环 CW（a<0）
    if (not is_hole and a < 0) or (is_hole and a > 0):
        pts = [pts[0]] + pts[1:][::-1]
    i = min(range(len(pts)), key=lambda k: pts[k])
    return pts[i:] + pts[:i]


def _ring_text(pts):
    return ";".join(f"{x:.2f},{y:.2f}" for x, y in pts)


def canonical_ring_hash(ring, is_hole=False):
    txt = _ring_text(canonical_ring(ring, is_hole))
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def _main_part(poly):
    if poly is None or poly.is_empty:
        return None
    if poly.geom_type == "MultiPolygon":
        parts = [g for g in poly.geoms if g.area > 0]
        return max(parts, key=lambda g: g.area) if parts else None
    if poly.geom_type == "Polygon":
        return poly
    return None


def fingerprint_of(poly_stage):
    """stage 帧 Polygon → {area, centroid, canonical_ring_hash,
    geometry_hash}；不可指纹化返回 None。"""
    p = _main_part(poly_stage)
    if p is None:
        return None
    ext_txt = _ring_text(canonical_ring(list(p.exterior.coords),
                                        is_hole=False))
    ext_hash = hashlib.sha256(ext_txt.encode("utf-8")).hexdigest()
    hole_hashes = sorted(
        canonical_ring_hash(list(h.coords), is_hole=True)
        for h in p.interiors)
    geo = hashlib.sha256(
        (ext_txt + "|" + ",".join(hole_hashes)).encode("utf-8")
    ).hexdigest()
    c = p.centroid
    return {"area": round(float(p.area), 2),
            "centroid": [round(float(c.x), 2), round(float(c.y), 2)],
            "canonical_ring_hash": ext_hash,
            "geometry_hash": geo}
