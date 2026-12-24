# -*- coding: utf-8 -*-
"""道路制图规范单一入口（v6.66 item15，NC-3/NC-5/NC-6）。

规范依据 ISSprOM 2019-2 Rev.6（item10 审计逐条核对）：
- §4.5-501：硬实表面面；棕色深浅 shall 表达车/人交通量
  差异——棕 50%＝重交通、30%＝轻交通。分档界线规范沉默，
  下表为制图员判断（item11 R2 成图方法：干道/主车行重档，
  人行/广场/前场/次要内部路/居住区路轻档），逐项标注。
- §4.5-505：无平整硬表面的步道/粗糙车道；条文图式棕
  30%。GPT 对齐轮裁定 3：505 恒 30% 轻档色、不跟随
  501 重档（505 不是交通量符号，重档棕会冒充干道
  交通量）；与 §4.5-505「颜色 shall 与 501 相同」的
  字面张力登记在规范文档，不静默。
- §4.5-501.3：铺装地散树，最小宽 2.2 mm、最小面积
  6.25 mm²（100 m² @1:4000）；更小者省略/夸大/改 501。
- NC-3 已知偏离：铺装表面人行道曾分类 505（r101），与
  505 定义冲突。v6.68 patch1 取消 NC-3（Lijian
  2026-12-17「城市道路都是铺装面」）：非林地 footway/path
  无未铺装证据改判 501，开关 ORIMAP_PAVED_FOOTWAY_501
  默认开、=0 恢复 r101。普查仍逐轮公告 paved505 残量
  （林地语境等），不以沉默冒充清零。

具体 RGB 规范不给（§3.5 色值在独立色彩文件）：轻档沿用
项目实测色 #E9A877（r106 trace paved），重档为同色系加深
的项目判断色——网屏百分比是语义档位，不是 RGB 字面值。
"""
import json
import math
import os

# 501 两档填色（PNG）。轻档＝既有单常量（QE 轻档面/带逐
# 像素不变）；重档加深一档，仍在仪器色板就近归类内
# （距轻档色 max-abs 32，verify PAL 归码 2 paved 不变）。
PAVED_FILL_LIGHT = "#E9A877"   # 棕 30% 轻交通（§4.5-501）
PAVED_FILL_HEAVY = "#C98A5C"   # 棕 50% 重交通（§4.5-501；RGB 判断）

# 交通档判据表（判断，规范只给两档语义）：道路角色定档。
# 重档＝干道/主车行骨架；轻档＝次要内部路、居住区路、
# 服务路、步行/骑行系统。*_link 随主线同档。
HEAVY_HIGHWAYS = frozenset({
    "motorway", "motorway_link", "trunk", "trunk_link",
    "primary", "primary_link", "secondary", "secondary_link",
    "tertiary", "tertiary_link",
})
LIGHT_HIGHWAYS = frozenset({
    "residential", "unclassified", "service", "living_street",
    "pedestrian", "footway", "path", "cycleway", "bridleway",
    "track", "steps", "corridor", "construction",
})

# 框架/地区配置分离（GPT 裁定 3，B：通用框架＋地区配置）：
# 判据表是配置不是地点逻辑——框架给默认表，地区配置
# config/<地区>/road-tier.json 经 region.json defaults
# 以 ORIMAP_ROAD_TIER_CONFIG 注入覆盖；无地区配置时用
# 框架默认并在公告中明示来源。面积不进判据（面积≠
# 交通强度：大停车场恒轻档，见 paved_area_tier）。
DEFAULT_TIER_CONFIG = {
    "heavy_highways": sorted(HEAVY_HIGHWAYS),
    "light_highways": sorted(LIGHT_HIGHWAYS),
    "paved_area_tier": "light",
    "symbol_505_fill_tier": "light",
    "source": "framework default (road_standard)",
}
_TIER_CACHE = {}


def load_tier_config(path=None):
    """地区判据表加载：path/env 指定 JSON 覆盖框架默认。

    文件缺失/解析失败回框架默认（调用方公告来源，不
    静默冒充地区配置）；结果按 (path, mtime) 缓存。
    """
    cfg_path = path or os.environ.get(
        "ORIMAP_ROAD_TIER_CONFIG") or None
    if not cfg_path:
        return dict(DEFAULT_TIER_CONFIG)
    try:
        mtime = os.path.getmtime(cfg_path)
    except OSError:
        cfg = dict(DEFAULT_TIER_CONFIG)
        cfg["source"] = ("framework default (region config "
                         f"missing: {cfg_path})")
        return cfg
    key = (cfg_path, mtime)
    if key in _TIER_CACHE:
        return dict(_TIER_CACHE[key])
    try:
        with open(cfg_path, encoding="utf-8") as f:
            raw = json.load(f)
        cfg = dict(DEFAULT_TIER_CONFIG)
        for k in ("heavy_highways", "light_highways",
                  "paved_area_tier", "symbol_505_fill_tier"):
            if k in raw:
                cfg[k] = raw[k]
        cfg["source"] = f"region config {cfg_path}"
    except Exception as exc:
        cfg = dict(DEFAULT_TIER_CONFIG)
        cfg["source"] = ("framework default (region config "
                         f"unreadable: {exc})")
    _TIER_CACHE[key] = dict(cfg)
    return cfg


def traffic_tier(highway, config=None):
    """highway 类 → "heavy"/"light"（判据表在配置，见上）。

    未知/缺失类默认轻档：无骨架证据不冒充重交通（与
    「无硬表面证明不得判 501」同一保守方向）。铺装面
    （areas paved/paved_trees、停车场、广场、前场）无
    highway 类，恒轻档——面积≠交通强度（GPT 裁定 3：
    大停车场轻档，面积大不升重档）。
    """
    cfg = config or load_tier_config()
    hw = str(highway or "").strip().lower()
    heavy = {str(h).lower()
             for h in cfg.get("heavy_highways") or ()}
    return "heavy" if hw in heavy else "light"


def paved_area_tier(area_m2=None, config=None):
    """铺装面档位：恒配置 paved_area_tier（默认轻档）。

    area_m2 只为签名明示「面积不参与」——大停车场/
    大广场面积再大也不升重档（面积≠交通强度）。
    """
    cfg = config or load_tier_config()
    tier = str(cfg.get("paved_area_tier") or "light").lower()
    return "heavy" if tier == "heavy" else "light"


def band_fill(symbol, highway, style="sprint", config=None):
    """成带符号填色：501 按交通档两档；505 恒 30% 轻档。

    GPT 裁定 3：505 保持 30%、不跟随重档（505 图式
    棕 30%，且 505 非交通量符号）。森林式样 502 是
    ISOM 符号、两档不适用，本函数只管 sprint。
    """
    cfg = config or load_tier_config()
    if symbol == "505":
        tier = str(cfg.get("symbol_505_fill_tier")
                   or "light").lower()
        return (PAVED_FILL_HEAVY if tier == "heavy"
                else PAVED_FILL_LIGHT)
    if symbol == "501":
        return (PAVED_FILL_HEAVY
                if traffic_tier(highway, cfg) == "heavy"
                else PAVED_FILL_LIGHT)
    return PAVED_FILL_LIGHT


def omap_501_codes(highway, config=None):
    """501 带在 .omap 符号集的档位足迹线链：重档 501.19
    （heavy traffic footprint 4 m）、轻档 501.9（light
    traffic footprint 4 m）——同足迹宽、只换档位色，与
    PNG 两档同判据。旧口径一律 501.19（全图重交通）废止。
    """
    if traffic_tier(highway, config) == "heavy":
        return ["501.19", "501.18", "501.17"]
    return ["501.9", "501.8", "501.7"]


def meets_5013(poly, scale):
    """501.3 最小尺寸门（§4.5-501.3）：最小宽 2.2 mm、
    最小面积 6.25 mm²，纸面毫米随比例尺换算地面量。
    宽以腐蚀检验（buffer(-w/2) 非空）量内切宽，与
    ground_identity.meets_402 同法。"""
    if poly is None or getattr(poly, "is_empty", True):
        return False
    mm = float(scale) / 1000.0          # 1 mm 纸面＝地面 m
    if poly.area < 6.25 * mm * mm:
        return False
    try:
        return not poly.buffer(-1.1 * mm).is_empty
    except Exception:
        return False


def _piece_len(coords):
    return sum(math.dist(a, b)
               for a, b in zip(coords, coords[1:]))


def census_plans(plans, config=None):
    """终局绘制计划普查（公告账，纯函数）。

    返回 dict：
    - tier_len：{("501"/"505", "heavy"/"light"): 米} 带长
      （505 恒 light——填色恒 30%，不跟随重档）；
    - paved505_n / paved505_m：直接 surface 证据为铺装
      却分类 505（NC-3 一级：direct）；
    - context505_n / context505_m：语境推定铺装 505
      （NC-3 二级：inferred，单列不混账）；
    - nc3_tiers：材质三级证据普查（GPT 裁定 1）——
      direct_surface / inferred / no_evidence 三级
      段数与长，另 unpaved_evidence（有未铺装证据、
      505 分类成立）单列不冒充无证据；
    - tier_config_source：判据表来源（框架默认/地区配置）。
    长度按计划 pieces 实长（绘制口径，吸收/裁段后）。
    v6.68 patch1 后 paved505 应大幅下降（残量多为林地
    语境铺装步道）；开关 =0 时恢复 r101 旧量。
    """
    cfg = config or load_tier_config()
    tier_len = {}
    tiers = {k: {"n": 0, "m": 0.0} for k in (
        "direct_surface", "inferred", "no_evidence",
        "unpaved_evidence")}
    out = {"tier_len": tier_len, "paved505_n": 0,
           "paved505_m": 0.0, "context505_n": 0,
           "context505_m": 0.0, "nc3_tiers": tiers,
           "tier_config_source": cfg.get("source")}
    for plan in plans or ():
        sym = plan.get("symbol")
        length = sum(_piece_len(pc)
                     for pc in plan.get("pieces") or ()
                     if len(pc) >= 2)
        if sym == "501":
            key = f"{sym}|{traffic_tier(plan.get('hw'), cfg)}"  # v668 JSON-safe
            tier_len[key] = tier_len.get(key, 0.0) + length
        elif sym == "505":
            key = "505|light"
            tier_len[key] = tier_len.get(key, 0.0) + length
            if plan.get("surface_class") == "paved":
                out["paved505_n"] += 1
                out["paved505_m"] += length
                tier_name = "direct_surface"
            elif plan.get("context_paved_prior"):
                out["context505_n"] += 1
                out["context505_m"] += length
                tier_name = "inferred"
            elif plan.get("surface_class") == "unpaved":
                tier_name = "unpaved_evidence"
            else:
                tier_name = "no_evidence"
            tiers[tier_name]["n"] += 1
            tiers[tier_name]["m"] += length
    return out


def declaration_lines(census):
    """公告行（日志/.omap notes 共用同一文本，数字不漂移）。

    两档行恒发（分档在位证据）；NC-3 行恒发——偏离为零
    时明说零，不以沉默冒充已修复或不存在。NC-3 按
    材质三级证据报数（直接 surface/推断/无证据）。
    """
    tl = census.get("tier_len") or {}
    tiers = census.get("nc3_tiers") or {}

    def _t(name):
        d = tiers.get(name) or {}
        return f"{d.get('n', 0)} 段／{d.get('m', 0.0):.0f} m"

    lines = [
        "道路规范：501 交通量两档（ISSprOM §4.5-501 shall；"
        "分档判据表在地区配置/框架默认，来源："
        f"{census.get('tier_config_source') or 'framework'}；"
        "见 docs/mapping-standard-roads.md）"
        f"——501 重档 {tl.get('501|heavy', tl.get(('501','heavy'),0.0)):.0f} m／"
        f"轻档 {tl.get('501|light', tl.get(('501','light'),0.0)):.0f} m；"
        f"505 恒棕 30% 轻档色 {tl.get('505|light', tl.get(('505','light'),0.0)):.0f} m"
        "（不跟随 501 重档，GPT 裁定 3）；"
        "铺装面/停车场/广场恒轻档（面积≠交通强度，判断）",
        ("道路规范：NC-3 已取消（v6.68 patch1，城市步道"
         "改判 501；ORIMAP_PAVED_FOOTWAY_501=0 恢复 r101）"
         if os.environ.get("ORIMAP_PAVED_FOOTWAY_501", "1")
         != "0" else
         "道路规范：⚠ 已知偏离 NC-3（开关关闭，r101 口径）"
         "——铺装表面人行道仍分类 505")
        + f"；铺装证据却分类 505 残量 "
        f"{census.get('paved505_n', 0)} 段／"
        f"{census.get('paved505_m', 0.0):.0f} m"
        "（ISSprOM §4.5-505 定义为无平整硬表面，应 501；"
        "残量逐轮公告不静默）；"
        "材质三级证据普查（505 全量）：直接 surface "
        f"{_t('direct_surface')}、推断 {_t('inferred')}、"
        f"无证据 {_t('no_evidence')}"
        f"（另有未铺装证据 {_t('unpaved_evidence')}，"
        "505 分类成立、不计无证据）",
    ]
    return lines
