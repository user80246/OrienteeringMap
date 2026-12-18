"""实勘判读回灌（field feedback）：Lijian 2026-11-16 定。

数据分层口径：实勘判读是最新的数据层。生成器启动时读取
field-feedback/ 目录里的判读包（*.resolved.json，编辑器/
实勘助手判读结果）及其配套的实勘包（*.surveypkg.json，
提供条目坐标），把已判结论作为覆盖层应用到本次生成：

- 判读「小广场」（与图不符＋备注广场，或结构化 plaza）：
  该点周边路径线压掉，改为铺装地面（ISSprOM 501 面）；
- 路径类条目判读「不存在」：压掉该点附近的路径段；
- 植被改级判读（「应为 405」等）：不在此处理——走植被
  知识库的实勘样本通道（样本入库后裁决时覆盖先验）；
- 「与图一致」：无动作。

回灌是数据层处理：被压掉的段不会再生成核勘项，广场面
按普通铺装面参与后续综合与渲染。应用明细由调用方打印
并写入出图台账，保证可追溯。
"""

import json
from pathlib import Path

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

import governance as _gov

PATH_HINTS = ("路径", "小径", "步道", "道路", "径路")


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def find_feedback(feedback_dir):
    """扫描回灌目录，返回 [(resolved_dict, {item_id: (lat, lon,
    type)})]。判读包与实勘包按 mapName 配对；配不到坐标表的
    判读包跳过（无坐标无法回灌）。"""
    out = []
    d = Path(feedback_dir)
    if not d.is_dir():
        return out
    pkgs = {}
    for f in sorted(d.glob("*.surveypkg.json")):
        data = _load_json(f)
        if data and data.get("items"):
            pkgs[data.get("mapName") or f.stem] = {
                it["id"]: (it["lat"], it["lon"], it.get("type", ""))
                for it in data["items"] if "id" in it}
    for f in sorted(d.glob("*.resolved.json")):
        data = _load_json(f)
        if not data or not isinstance(data.get("verdicts"), dict):
            continue
        coords = pkgs.get(data.get("mapName"))
        if coords is None and len(pkgs) == 1:
            coords = next(iter(pkgs.values()))
        if coords:
            out.append((data, coords))
    return out


def apply_field_feedback(areas, roads, org_meta, buildings, proj,
                         half_w, half_h, feedback_dir):
    """应用回灌覆盖层。返回 (areas, roads, applied)，
    applied = [{item, action, lat, lon, detail}]。
    roads 与 org_meta["road_meta"] 平行，压段时同步删除。"""
    applied = []
    packs = find_feedback(feedback_dir)
    if not packs:
        return areas, roads, applied
    road_meta = org_meta.get("road_meta") or []
    # 治理 G1（v6.66）：回灌按索引压道路段并同步删
    # road_meta、按配对追加广场面——两对平行表入口先验。
    # area_meta 缺失/非 list 不再静默只追加 areas 一侧
    # （旧口径制造失同步且无公告），在此具名报错，
    # 由调用方公告「回灌跳过」整包不应用。
    _gov.check_pairing(roads, road_meta,
                       "apply_field_feedback roads 入口")
    if not isinstance(org_meta.get("area_meta"), list):
        raise _gov.HandOffError(
            "[治理 G1] 配对校验失败 @ apply_field_feedback "
            "入口：org_meta['area_meta'] 缺失或非 list，"
            "广场面无从配对追加——拒绝只追加 areas 一侧")
    _gov.check_pairing(areas, org_meta["area_meta"],
                       "apply_field_feedback areas 入口",
                       contract="prefix")
    bld_u = None
    if buildings:
        try:
            bld_u = unary_union(buildings)
        except Exception:
            bld_u = None

    def _inside(lat, lon):
        x, y = proj(lat, lon)
        return abs(x) <= half_w and abs(y) <= half_h, x, y

    drop_idx = set()
    for data, coords in packs:
        for item_id, v in (data.get("verdicts") or {}).items():
            if item_id not in coords:
                continue
            lat, lon, itype = coords[item_id]
            inside, px, py = _inside(lat, lon)
            if not inside:
                continue
            verdict = str(v.get("verdict") or "")
            note = str(v.get("note") or "")
            is_plaza = ("广场" in note or "广场" in verdict
                        or v.get("correction") == "plaza")
            is_absent = verdict == "不存在"
            if is_plaza:
                pt = Point(px, py)
                parts = [pt.buffer(10.0)]
                for i, (_hw, cs) in enumerate(roads):
                    if len(cs) < 2:
                        continue
                    try:
                        seg = LineString(cs)
                    except Exception:
                        continue
                    if seg.distance(pt) <= 20.0:
                        parts.append(seg.buffer(3.0))
                try:
                    patch = unary_union(parts)
                    if bld_u is not None:
                        patch = patch.difference(bld_u)
                    subs = [g for g in getattr(patch, "geoms", [patch])
                            if g.geom_type == "Polygon"
                            and not g.is_empty]
                    subs.sort(key=lambda g: -g.area)
                    patch = None
                    for g in subs:
                        if g.distance(pt) <= 10.5:
                            patch = g
                            break
                    if patch is None and subs:
                        patch = subs[0]
                except Exception:
                    patch = None
                if patch is None or patch.is_empty:
                    continue
                # 治理 G1（v6.66）：经 append_pair 同步追加
                # （入口已验 area_meta 为 list；prefix 时
                # 补齐 None 占位并公告，不错配旧面）。
                areas, org_meta["area_meta"] = _gov.append_pair(
                    areas, org_meta["area_meta"],
                    ("paved", patch), {
                        "evidence": f"实勘判读回灌：{item_id} 判「小广场」",
                        "confidence": "high",
                        "key": "feedback_plaza"},
                    "apply_field_feedback 广场面")
                # 压掉面内路径段（中点落面内或大半在面内）
                for i, (_hw, cs) in enumerate(roads):
                    if len(cs) < 2:
                        continue
                    try:
                        seg = LineString(cs)
                        mid = seg.interpolate(0.5, normalized=True)
                        if patch.contains(mid) or \
                                patch.intersection(seg).length \
                                > 0.5 * seg.length:
                            drop_idx.add(i)
                    except Exception:
                        continue
                applied.append({
                    "item": item_id, "action": "plaza",
                    "lat": lat, "lon": lon,
                    "detail": f"判读「{verdict}／{note}」→ 铺装广场面 "
                              f"{patch.area:.0f} m²，面内路径段压制"})
            elif is_absent and any(h in itype for h in PATH_HINTS):
                pt = Point(px, py)
                n0 = len(drop_idx)
                for i, (_hw, cs) in enumerate(roads):
                    if len(cs) < 2:
                        continue
                    try:
                        if LineString(cs).distance(pt) <= 12.0:
                            drop_idx.add(i)
                    except Exception:
                        continue
                if len(drop_idx) > n0:
                    applied.append({
                        "item": item_id, "action": "absent",
                        "lat": lat, "lon": lon,
                        "detail": "判读「不存在」→ 压掉附近路径段 "
                                  f"{len(drop_idx) - n0} 段"})
    if drop_idx:
        # 治理 G1（v6.66）：入口已验 roads/road_meta
        # strict，两表同索引集同步删除；旧条件
        # len(road_meta)==len(org_meta road_meta) 恒真
        # 式守卫已撤（它从不查 roads 侧长度）。
        roads = [r for i, r in enumerate(roads) if i not in drop_idx]
        org_meta["road_meta"] = [
            m for i, m in enumerate(road_meta)
            if i not in drop_idx]
    return areas, roads, applied
