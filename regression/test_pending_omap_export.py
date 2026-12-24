# -*- coding: utf-8 -*-
"""浅蓝 pending .omap 导出回归（2026-12-23 评审阻断项）。

覆盖：四类 pending（veg_pending/forest_provisional/
forest_unknown/garden_unconfirmed）进自定义工作符号 X901
（非 ISSprOM 冒充）、五字段 tags（confirmed 空/candidate/
reason 非空/render/export_status）、provisional 不冒充
confirmed、填色最低颜色优先级不覆盖基底、回读审计
（数量/唯一面积对台账、基底重叠报告、汇总差）、侧车
export_status 与 notes 披露、无 pending 时不注入符号、
forest 图式、MultiPolygon/图框裁剪/框外、pending_meta
细化与防冒充守卫、篡改 XML 审计必失败。
运行：python regression/test_pending_omap_export.py
"""
import json
import os
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import MultiPolygon, box

import omap_export as ox
import orienteering_map as om

PASS = []
NS = "{http://openorienteering.org/apps/mapper/xml/v2}"


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


def make_ctx(areas, canopy, style="sprint", scale=4000,
             summary="auto", pending_meta=None):
    frame = box(-200, -200, 200, 200)
    ctx = {
        "title": "pending export synthetic",
        "proj": om.Projector(49.24, -123.11),
        "lat": 49.24, "lon": -123.11,
        "scale": scale, "style": style, "interval": 2.0,
        "decl_deg": 0.0, "half_w": 200, "half_h": 200,
        "areas": areas, "canopy": canopy, "oob": [],
        "buildings": [], "roads": [], "road_levels": [],
        "waters_line": [], "barriers": [], "railways": [],
        "powerlines": [], "aerialways": [], "cliffs": [],
        "bridges": [], "points": [], "peaks": [],
        "contour_pack": {"lines": []}, "elev": None,
        "sea_fill": None,
    }
    if summary == "auto":
        ctx["unresolved_summary"] = ox.summarize_unresolved(
            areas, canopy, None, frame_poly=frame)
    elif summary is not None:
        ctx["unresolved_summary"] = summary
    if pending_meta is not None:
        ctx["pending_meta"] = pending_meta
    return ctx


def parse(path):
    root = ET.parse(path).getroot()
    symbols = {s.get("id"): s for s in root.iter(f"{NS}symbol")
               if s.get("id") is not None}
    objs = []
    # 只取 map part 对象（符号定义内也有 <object> 元素）
    for objs_el in root.iter(f"{NS}objects"):
        for o in objs_el.findall(f"{NS}object"):
            tags = {t.get("k"): t.text
                    for t in o.iter(f"{NS}t")}
            objs.append((o, tags))
    return root, symbols, objs


def pending_objs(objs, symbols):
    return [(o, t) for o, t in objs
            if symbols[o.get("symbol")].get("code") == "X901"]


# ---- 主场景：四类 pending + 基底重叠 + 其他未决 ----
areas = [
    ("park", box(-200, -200, 0, 200)),          # 已确认基底
    ("veg_pending", box(-100, -50, 50, 50)),    # 与 park 重叠
    ("forest_provisional", box(50, -50, 150, 50)),
    ("forest_unknown", box(50, 60, 150, 110)),
    ("garden_unconfirmed", box(-150, 60, -60, 110)),
    ("green_ground", box(-50, 120, 50, 160)),   # 仍不导出
]
canopy = [("veg_walk", box(120, -150, 180, -80)),
          ("veg_pending", box(120, 120, 180, 170))]
with tempfile.TemporaryDirectory() as td:
    path, stats = ox.export_omap(
        os.path.join(td, "t.omap"), make_ctx(areas, canopy))
    root, symbols, objs = parse(path)
    pend = pending_objs(objs, symbols)
    sidecar = json.load(open(path + ".unresolved.json"))
    notes = root.find(f"{NS}notes").text
    audit = stats["_pending_export_audit"]

    check("5 pending objects exported (4 areas + 1 canopy)",
          len(pend) == 5)
    check("pending objects first in object list (lowest)",
          all(symbols[o.get("symbol")].get("code") == "X901"
              for o, _t in objs[:5]))
    work = [s for s in symbols.values()
            if s.get("code") == "X901"]
    check("working symbol X901 exists, name says working/"
          "non-ISSprOM",
          len(work) == 1 and "working" in work[0].get("name")
          and "non-ISSprOM" in work[0].get("name"))
    check("X901 is combined symbol type 16",
          work[0].get("type") == "16")
    syms_el = root.find(f"{NS}barrier").find(f"{NS}symbols")
    check("symbols/colors count attrs updated after injection",
          int(syms_el.get("count"))
          == len(syms_el.findall(f"{NS}symbol")) == 188
          and int(root.find(f"{NS}colors").get("count")) == 33)
    colors = root.find(f"{NS}colors").findall(f"{NS}color")
    prios = [int(c.get("priority")) for c in colors]
    fill = [s for s in symbols.values()
            if s.get("code") == "X901.1"][0]
    fill_prio = int(fill.find(f"{NS}area_symbol")
                    .get("inner_color"))
    check("pale-blue fill is lowest colour priority "
          "(max priority, below all standard colours)",
          fill_prio == max(prios) == 32)
    check("fill colour named working/non-ISSprOM",
          any("working" in (c.get("name") or "")
              for c in colors
              if int(c.get("priority")) == fill_prio))
    line = [s for s in symbols.values()
            if s.get("code") == "X901.2"][0]
    ls = line.find(f"{NS}line_symbol")
    check("boundary is dashed blue line",
          int(ls.get("dash_length")) > 0
          and int(ls.get("break_length")) > 0)
    check("no pending object uses a standard symbol",
          all(symbols[o.get("symbol")].get("code") == "X901"
              for o, t in objs
              if t.get("export_status")
              == "exported_working_symbol"))
    fields = ("confirmed_class", "candidate_class",
              "pending_reason", "render_class",
              "export_status")
    check("every pending object carries all five fields",
          all(all(f in t for f in fields) for _o, t in pend))
    check("confirmed_class empty on every pending object",
          all(not (t.get("confirmed_class") or "").strip()
              for _o, t in pend))
    check("pending_reason non-empty on every object",
          all((t.get("pending_reason") or "").strip()
              for _o, t in pend))
    by_kind = {}
    for _o, t in pend:
        by_kind.setdefault(t["kind"], []).append(t)
    check("forest_provisional candidate=405, confirmed empty",
          by_kind["forest_provisional"][0]
          ["candidate_class"] == "405"
          and not by_kind["forest_provisional"][0]
          ["confirmed_class"])
    check("garden_unconfirmed candidate=520",
          by_kind["garden_unconfirmed"][0]
          ["candidate_class"] == "520")
    check("veg_pending/forest_unknown candidate empty "
          "(no guessed class)",
          all(not (t.get("candidate_class") or "")
              for k in ("veg_pending", "forest_unknown")
              for t in by_kind[k]))
    check("render_class == kind, export_status exact",
          all(t["render_class"] == t["kind"]
              and t["export_status"]
              == "exported_working_symbol"
              for _o, t in pend))
    check("reason codes distinct per kind",
          len({t["pending_reason"] for _o, t in pend}) == 4)
    check("object_id source:index:kind traceable",
          {t["object_id"] for _o, t in pend} == {
              "areas:1:veg_pending",
              "areas:2:forest_provisional",
              "areas:3:forest_unknown",
              "areas:4:garden_unconfirmed",
              "canopy:1:veg_pending"})
    check("green_ground still not exported (no ruling)",
          not any(t.get("kind") == "green_ground"
                  or t.get("finch") == "area:green_ground"
                  for _o, t in objs))
    check("audit ok on exported file", audit["ok"]
          and not audit["failures"])
    check("audit reconciles count/unique area vs ledger",
          audit["ledger_reconciled"]
          and audit["objects"] == 5
          and audit["ledger"]["faces"] == 5
          and all(abs(v["area_delta_m2"])
                  <= max(2.0, 0.015
                         * v["clipped_unique_area_m2"])
                  for v in audit["ledger"]["by_kind"]
                  .values()))
    check("audit reports base overlap >0 with warning "
          "(park under veg_pending/garden_unconfirmed)",
          audit["base_overlap_m2"] == 14500.0
          and any("重叠" in w for w in audit["warnings"]))
    check("summary delta zero (sidecar/footer basis kept)",
          all(v["faces_delta"] == 0
              and v["area_delta_m2"] == 0.0
              for v in audit["summary_delta"].values()))
    check("sidecar export_status per kind",
          sidecar["veg_pending"]["export_status"]
          == "exported_working_symbol"
          and sidecar["forest_provisional"]["export_status"]
          == "exported_working_symbol"
          and sidecar["green_ground"]["export_status"]
          == "not_exported_no_symbol_ruling")
    check("sidecar faces/area unchanged basis (totals)",
          sum(v["faces"] for v in sidecar.values()) == 6)
    check("notes disclose working symbol, not 'not exported' "
          "for pending",
          "working symbol X901" in notes
          and "confirmed_class empty" in notes
          and "Unresolved areas: 6 faces" in notes)
    check("stats pending export summary",
          stats["_pending_export"]["faces"] == 5
          and stats["_pending_export"]["objects"] == 5
          and stats["_pending_export"]["audit_ok"] is True
          and stats["_pending_export"]["symbol"]["code"]
          == "X901")
    # 独立回读审计（无台账：只审文件自洽）
    solo = ox.audit_pending_omap_export(path)
    check("standalone audit without ledger ok, "
          "ledger_reconciled=False",
          solo["ok"] and solo["ledger_reconciled"] is False
          and solo["objects"] == 5)
    # 篡改：confirmed_class 写 405 → 审计必须失败
    tree = ET.parse(path)
    for t in tree.getroot().iter(f"{NS}t"):
        if t.get("k") == "confirmed_class":
            t.text = "405"
            break
    bad = os.path.join(td, "bad.omap")
    tree.write(bad, encoding="UTF-8", xml_declaration=True)
    ledger = ox.pending_ledger(areas, canopy,
                               box(-200, -200, 200, 200))
    a_bad = ox.audit_pending_omap_export(bad, ledger=ledger)
    check("tampered confirmed_class=405 fails audit",
          not a_bad["ok"]
          and any("confirmed_class" in f
                  for f in a_bad["failures"]))
    # 篡改：删一个 pending 对象 → 数量对账失败
    tree = ET.parse(path)
    objs_el = tree.getroot().find(f".//{NS}objects")
    for o in list(objs_el):
        tags = {t.get("k"): t.text for t in o.iter(f"{NS}t")}
        if tags.get("object_id") \
                == "areas:2:forest_provisional":
            objs_el.remove(o)
            break
    bad2 = os.path.join(td, "bad2.omap")
    tree.write(bad2, encoding="UTF-8", xml_declaration=True)
    a_bad2 = ox.audit_pending_omap_export(bad2, ledger=ledger)
    check("deleted pending object fails count reconciliation",
          not a_bad2["ok"]
          and any("forest_provisional" in f
                  for f in a_bad2["failures"]))

# ---- 无 pending：不注入符号/颜色，审计干净 ----
with tempfile.TemporaryDirectory() as td:
    path, stats = ox.export_omap(
        os.path.join(td, "t.omap"),
        make_ctx([("park", box(-100, -100, 100, 100))], []))
    root, symbols, objs = parse(path)
    check("no pending -> no X901 symbol injected",
          not any((s.get("code") or "").startswith("X")
                  for s in symbols.values()))
    check("no pending -> colour table untouched (32 colours)",
          len(root.find(f"{NS}colors")
              .findall(f"{NS}color")) == 32)
    check("no pending -> audit ok, 0 objects, no sidecar",
          stats["_pending_export_audit"]["ok"]
          and stats["_pending_export"]["objects"] == 0
          and not os.path.exists(path + ".unresolved.json"))

# ---- forest 图式（ISOM 符号集）----
with tempfile.TemporaryDirectory() as td:
    path, stats = ox.export_omap(
        os.path.join(td, "t.omap"),
        make_ctx([("forest", box(-200, -200, 200, 200)),
                  ("forest_provisional",
                   box(-50, -50, 50, 50))],
                 [], style="forest", scale=10000))
    root, symbols, objs = parse(path)
    pend = pending_objs(objs, symbols)
    check("forest style: provisional exported as X901",
          len(pend) == 1
          and pend[0][1]["candidate_class"] == "405"
          and stats["_pending_export_audit"]["ok"])
    check("forest style: symbol ids after ISOM max (191-193), "
          "fill priority 35",
          stats["_pending_export"]["symbol"]["symbol_id"]
          == 193
          and stats["_pending_export"]["symbol"]
          ["fill_color_priority"] == 35)

# ---- MultiPolygon / 图框裁剪 / 框外整面 ----
mp = MultiPolygon([box(-100, -100, -50, -50),
                   box(50, 50, 100, 100)])
areas2 = [("veg_pending", mp),
          ("veg_pending", box(150, -50, 300, 50)),   # 半出框
          ("forest_unknown", box(300, 300, 400, 400))]  # 框外
with tempfile.TemporaryDirectory() as td:
    path, stats = ox.export_omap(
        os.path.join(td, "t.omap"), make_ctx(areas2, []))
    root, symbols, objs = parse(path)
    pend = pending_objs(objs, symbols)
    check("MultiPolygon -> 2 objects same object_id; "
          "clipped face 1; outside face 0",
          len(pend) == 3
          and sum(1 for _o, t in pend
                  if t["object_id"] == "areas:0:veg_pending")
          == 2)
    check("audit ok with split/clip/outside ledger",
          stats["_pending_export_audit"]["ok"]
          and stats["_pending_export"]["faces"] == 3)

# ---- pending_meta 细化 + 防冒充守卫 ----
meta = {"areas:0:forest_provisional": {
            "pending_reason": "aoa_out_of_domain",
            "confirmed_class": "405",
            "candidate_class": "406"}}
with tempfile.TemporaryDirectory() as td:
    path, stats = ox.export_omap(
        os.path.join(td, "t.omap"),
        make_ctx([("forest_provisional",
                   box(-50, -50, 50, 50))], [],
                 pending_meta=meta))
    root, symbols, objs = parse(path)
    pend = pending_objs(objs, symbols)
    t = pend[0][1]
    check("pending_meta reason override honoured",
          t["pending_reason"] == "aoa_out_of_domain")
    check("confirmed/candidate override rejected "
          "(anti-impersonation guard)",
          not t["confirmed_class"]
          and t["candidate_class"] == "405"
          and stats["_pending_export_audit"]["ok"])

# ---- 无汇总传入：侧车由台账补 pending 项 ----
with tempfile.TemporaryDirectory() as td:
    path, stats = ox.export_omap(
        os.path.join(td, "t.omap"),
        make_ctx([("veg_pending", box(-50, -50, 50, 50)),
                  ("green_ground", box(60, -50, 120, 50))],
                 [], summary=None))
    sidecar = json.load(open(path + ".unresolved.json"))
    check("no summary: sidecar pending from ledger + "
          "green_ground internal count",
          sidecar["veg_pending"]["faces"] == 1
          and sidecar["veg_pending"]["area_m2"] == 10000.0
          and sidecar["veg_pending"]["export_status"]
          == "exported_working_symbol"
          and sidecar["green_ground"]["export_status"]
          == "not_exported_no_symbol_ruling"
          and stats["_pending_export_audit"]["ok"])

# ---- 分类口径不变：汇总仍计 pending 为未决 ----
summ = ox.summarize_unresolved(
    [("veg_pending", box(0, 0, 10, 10)),
     ("forest_provisional", box(20, 0, 30, 10))],
    [], None, frame_poly=box(-100, -100, 100, 100))
check("summarize_unresolved still counts pending "
      "(classification unchanged, no relabel clearing)",
      summ["veg_pending"]["faces"] == 1
      and summ["forest_provisional"]["faces"] == 1)

n_fail = sum(1 for _n, ok in PASS if not ok)
print(f"\n{len(PASS) - n_fail}/{len(PASS)} PASS")
sys.exit(1 if n_fail else 0)
