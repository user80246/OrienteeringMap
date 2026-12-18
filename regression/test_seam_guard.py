# -*- coding: utf-8 -*-
"""退化缝/点接触叶瓣普查守关回归（v6.66 item2b）。

守的错误类：organise 差分产出外环含长直线退化缝、叶瓣
仅靠点接触/发丝走廊与主体相连的硬面（P679-B：88.90 m
缝、160.94 m² 叶瓣），后续带差分切断另一端连接即分裂、
守关暂停，且产出时无任何公告。通用机制：governance
G5 在 stamp_pairs 交接点对新硬面几何普查（point-contact
/ seam-strip / hairline-slit 三判据），检出具名公告
计数与位置，不改几何、不阻断；正常面静默。

离线合成几何，无网络/数据依赖。用法（包根目录）：
    python regression/test_seam_guard.py
退出码 0 全过、1 有失败。
"""
import contextlib
import io
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.pop("ORIMAP_GOV_META_SYNC", None)

from shapely.geometry import MultiPolygon, Polygon, box  # noqa: E402

import governance as gov  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def types(findings):
    return sorted(f["type"] for f in findings)


# 1 合成发丝走廊叶瓣：主体＋0.04 m 宽走廊＋叶瓣，
#   微侵蚀即分裂 → point-contact 必须检出
hairline = Polygon([
    (0, 0), (40, 0), (40, 19.98), (60, 19.98), (60, 10),
    (80, 10), (80, 30), (60, 30), (60, 20.02), (40, 20.02),
    (40, 40), (0, 40)])
found = gov.seam_findings(hairline)
check("hairline-neck lobe detected",
      "point-contact" in types(found), str(found))

# 2 合成退化缝窄条：大主体内一条 80 m 长、2.3 m 宽窄条
#   由两条长直边（外环段↔洞环段）夹出 → seam-strip
seam_strip = Polygon(
    [(0, 0), (100, 0), (100, 50), (0, 50)],
    holes=[[(10, 47.7), (90, 47.7), (90, 20), (10, 20)]])
found = gov.seam_findings(seam_strip)
check("seam-strip detected",
      "seam-strip" in types(found), str(found))

# 3 合成发丝缝：两臂被 0.2 m 宽、40 m 深的面外缝隔开
#   （边界自接近、仅臂根相连）→ hairline-slit
slit = Polygon([
    (0, 0), (100, 0), (100, 50), (60.1, 50), (60.1, 10),
    (59.9, 10), (59.9, 50), (0, 50)])
found = gov.seam_findings(slit)
check("hairline-slit detected",
      "hairline-slit" in types(found), str(found))

# 4 MultiPolygon 两部件仅点接触 → point-contact
touching = MultiPolygon([box(0, 0, 40, 40), box(40, 40, 80, 70)])
found = gov.seam_findings(touching)
check("multipolygon point-touch detected",
      "point-contact" in types(found), str(found))

# 5 正常面静默：矩形、L 形、宽环路、整面即窄条、
#   真实凹口（面外间距 2 m）、短窄条（<15 m）
normals = {
    "rectangle": Polygon([(0, 0), (60, 0), (60, 40), (0, 40)]),
    "L-shape": Polygon([(0, 0), (60, 0), (60, 20), (20, 20),
                        (20, 50), (0, 50)]),
    "wide ring": Polygon(
        [(0, 0), (100, 0), (100, 60), (0, 60)],
        holes=[[(10, 10), (90, 10), (90, 50), (10, 50)]]),
    "whole-face strip": Polygon(
        [(0, 0), (80, 0), (80, 2.3), (0, 2.3)]),
    "real notch": Polygon([
        (0, 0), (100, 0), (100, 50), (61, 50), (61, 10),
        (59, 10), (59, 50), (0, 50)]),
    "short strip": Polygon(
        [(0, 0), (100, 0), (100, 50), (0, 50)],
        holes=[[(40, 47.7), (50, 47.7), (50, 20), (40, 20)]]),
}
for name, geom in normals.items():
    found = gov.seam_findings(geom)
    check(f"normal silent: {name}", found == [], str(found))

# 6 交接点公告：stamp_pairs 对新硬面检出并公告计数+
#   位置；同几何再 stamp 不重复公告（指纹去重）；
#   非硬面 kind 不普查；几何不被改动
gov.reset()
areas = [("paved", seam_strip), ("forest", hairline),
         ("paved", normals["rectangle"])]
metas = [{}, {}, {}]
before = [p.wkb for _k, p in areas]
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    gov.stamp_pairs(areas, metas, prefix="test")
out = buf.getvalue()
check("stamp announces count+location",
      "治理 G5" in out and "新检出 1 面" in out
      and "第 0 面" in out and "seam-strip" in out, out)
check("stamp leaves geometry unchanged",
      [p.wkb for _k, p in areas] == before)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    gov.stamp_pairs(areas, metas, prefix="test")
check("re-stamp same geometry silent (dedupe)",
      buf.getvalue() == "", buf.getvalue())

# 7 census_seams 返回值与 reset 后可重检
gov.reset()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    hits = gov.census_seams(areas, "test-census")
check("census returns hits after reset",
      len(hits) == 1 and hits[0][0] == 0
      and hits[0][1] == "paved", str(hits))
gov.reset()

# 8 消费点普查（v6.66 验收）：缝面在 stamp 之后才组装
#   成形时，builtfix 入口/3b 两消费点 census 必须公告；
#   两点同几何只公告一次（指纹去重跨挂点）
gov.reset()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    gov.census_seams(areas, "builtfix 入口（母面消费前）")
    gov.census_seams(areas, "builtfix 3b 带差分应用前")
out = buf.getvalue()
check("consumption-point census announces once",
      out.count("新检出 1 面") == 1
      and "builtfix 入口" in out, out)
gov.reset()

print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s): {FAILS}")
    sys.exit(1)
print("All seam-guard checks passed.")
