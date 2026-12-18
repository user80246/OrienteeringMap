# -*- coding: utf-8 -*-
"""areas/area_meta 配对守关回归（v6.66 item1 zip 对齐审计）。

守的错误类：裸 zip(areas, area_meta) 在两表失同步时按
短表静默截断尾面（v6.48/v6.49 DTM 平面/绿岛未落图真
根）、同数异序时证据整体错位、prefix 下「两表各追加
一条」把新 meta 错配旧面、stamp 刷新指纹把错位合法化。
通用机制：配对消费只经 governance.paired()、追加只经
append_pair()，失同步具名报错（HandOffError）而非静默。

离线合成几何，无网络/数据依赖。用法（包根目录）：
    python regression/test_zip_alignment.py
退出码 0 全过、1 有失败。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.pop("ORIMAP_GOV_META_SYNC", None)

from shapely.geometry import box  # noqa: E402

import governance as gov  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def raises_handoff(fn):
    try:
        fn()
    except gov.HandOffError as e:
        return str(e)
    return None


def faces(n, kind="forest"):
    return [(kind, box(i * 10, 0, i * 10 + 5, 5))
            for i in range(n)]


def metas(n):
    return [{"evidence": f"e{i}", "key": f"k{i}"}
            for i in range(n)]


# 1 strict 对齐：全量产出，不截断
a, m = faces(3), metas(3)
out = list(gov.paired(a, m, "test-strict-aligned"))
check("paired strict aligned yields all", len(out) == 3
      and out[2][1]["key"] == "k2")

# 2 strict meta 短：尾面截断必须具名报错（核心错误类）
msg = raises_handoff(
    lambda: list(gov.paired(faces(3), metas(2),
                            "test-strict-truncated")))
check("paired strict truncated meta raises",
      msg is not None and "test-strict-truncated" in msg
      and "拒绝静默截断" in msg, msg or "")

# 3 strict meta 长：多余 meta 不得静默丢弃
msg = raises_handoff(
    lambda: list(gov.paired(faces(2), metas(3),
                            "test-strict-long-meta")))
check("paired strict long meta raises", msg is not None)

# 4 prefix：meta 短合法（只产前缀对，语义不变）；
#   meta 长仍破裂
out = list(gov.paired(faces(3), metas(2), "test-prefix",
                      contract="prefix"))
check("paired prefix yields prefix only", len(out) == 2)
msg = raises_handoff(
    lambda: list(gov.paired(faces(2), metas(3),
                            "test-prefix-long",
                            contract="prefix")))
check("paired prefix long meta raises", msg is not None)

# 5 同数异序：打标后交换 meta，paired 定位换位
a, m = faces(3), metas(3)
gov.stamp_pairs(a, m, prefix="t")
m[0], m[2] = m[2], m[0]
msg = raises_handoff(
    lambda: list(gov.paired(a, m, "test-swap")))
check("paired same-length swap raises",
      msg is not None and "换位" in msg, msg or "")

# 6 stamp 不洗白错位：交换后 stamp 必须报错而非刷新指纹
msg = raises_handoff(lambda: gov.stamp_pairs(a, m,
                                             prefix="t2"))
check("stamp_pairs refuses to legitimise swap",
      msg is not None)

# 7 stamp meta 过长报错（旧裸 zip 静默丢尾部 meta）
msg = raises_handoff(
    lambda: gov.stamp_pairs(faces(1), metas(2)))
check("stamp_pairs long meta raises", msg is not None)

# 8 append_pair strict：同步追加
a2, m2 = gov.append_pair(faces(2), metas(2),
                         ("paved", box(100, 0, 105, 5)),
                         {"key": "new"}, "test-append-strict")
check("append_pair strict", len(a2) == len(m2) == 3
      and m2[2]["key"] == "new")

# 9 append_pair prefix：补 None 占位＋公告，新 meta 与
#   新面同位（旧「各追加一条」会错配到索引 2 的旧面）
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    a2, m2 = gov.append_pair(faces(3), metas(2),
                             ("paved", box(100, 0, 105, 5)),
                             {"key": "new"},
                             "test-append-prefix")
check("append_pair prefix pads and aligns",
      len(a2) == len(m2) == 4 and m2[2] is None
      and m2[3]["key"] == "new"
      and "补齐 1 条" in buf.getvalue(),
      buf.getvalue().strip())

# 10 append_pair meta 过长报错
msg = raises_handoff(
    lambda: gov.append_pair(faces(1), metas(2),
                            ("paved", box(0, 0, 1, 1)),
                            {}, "test-append-long"))
check("append_pair long meta raises", msg is not None)

# 11 回放模式：破裂只公告、旧截断照旧（行为保持），
#    正常模式恢复报错
os.environ["ORIMAP_GOV_META_SYNC"] = "0"
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out = list(gov.paired(faces(3), metas(2),
                          "test-replay"))
os.environ.pop("ORIMAP_GOV_META_SYNC", None)
check("replay mode warns, does not raise",
      len(out) == 2 and "回放模式" in buf.getvalue())

# 12 消费点实装：generalisation 三处
import generalisation as gen  # noqa: E402

# 12a close_residential_blocks 失同步入口报错（重建截断
#     是破坏性丢失，不许带病重建）
msg = raises_handoff(lambda: gen.close_residential_blocks(
    faces(3, "residential"), metas(2), [],
    [], box(-100, -100, 100, 100)))
check("close_residential_blocks misaligned raises",
      msg is not None and "close_residential_blocks" in msg)

# 12b osm_veg_records prefix 语义不变（尾面无记录），
#     meta 过长报错
recs = gen.osm_veg_records(faces(3), metas(2))
check("osm_veg_records prefix semantics kept",
      len(recs) == 2)
msg = raises_handoff(
    lambda: gen.osm_veg_records(faces(2), metas(3)))
check("osm_veg_records long meta raises", msg is not None)

# 12c grade_canopy_faces meta 过长报错
msg = raises_handoff(lambda: gen.grade_canopy_faces(
    [], faces(2), metas(3), []))
check("grade_canopy_faces long meta raises",
      msg is not None)

# 12d forest_builtup prefix 入参：派生面 meta 与派生面
#     同位，旧面不被错配（审计实证的错配形）
bldgs = [box(10 + i * 3, 10, 12 + i * 3, 12)
         for i in range(8)]
a_in = [("park", box(200, 200, 260, 260)),
        ("forest", box(300, 200, 360, 260))]
m_in = [{"key": "park-meta"}]          # prefix：1/2
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    a_out, m_out, _b, _pts, derived, _n = \
        gen.forest_builtup(a_in, m_in, bldgs, [])
check("forest_builtup prefix append aligns",
      bool(derived) and len(a_out) == len(m_out)
      and m_out[0]["key"] == "park-meta"
      and m_out[1] is None
      and m_out[-1]["key"] == "derived_builtup"
      and a_out[-1][0] == "paved",
      f"areas {len(a_out)} metas {len(m_out)}")

# 13 lidar 崖下带重建：meta 随面穿过重排（旧口径长度
#    等但顺序错位）。以替身隔离地形判定，只验配对携带。
import lidar_lowband as lb  # noqa: E402

_orig_faces = lb.cliff_foot_floor_faces
_orig_apply = lb.apply_cliff_foot_floor
lb.cliff_foot_floor_faces = lambda grid: [box(0, 0, 5, 5)]


def _fake_apply(records, faces_, protect=None,
                dense_polys=None, complex_polys=None):
    if records and "_area_meta" in records[0]:
        return ([{"kind": "veg_fight",
                  "poly": box(500, 0, 505, 5),
                  "evidence": ""}],
                {"converted": 0, "split": 1, "area": 25.0,
                 "hits": []})
    return [], {"converted": 0, "split": 0, "area": 0.0,
                "hits": []}


lb.apply_cliff_foot_floor = _fake_apply
try:
    a_in = [("forest", box(0, 0, 5, 5)),
            ("paved", box(10, 0, 15, 5)),
            ("veg_slow", box(20, 0, 25, 5))]
    org = {"area_meta": [{"key": "forest-meta"},
                         {"key": "paved-meta"}]}  # prefix 2/3
    a_out, _st = lb.apply_cliff_foot_floor_all(
        [], list(a_in), org, grid=None)
    m_out = org["area_meta"]
    check("cliff floor rebuild carries meta with faces",
          [k for k, _p in a_out]
          == ["paved", "forest", "veg_slow", "veg_fight"]
          and len(m_out) == len(a_out) == 4
          and m_out[0]["key"] == "paved-meta"
          and m_out[1]["key"] == "forest-meta"
          and m_out[2] is None
          and m_out[3]["key"] == "cliff_foot_floor",
          f"kinds {[k for k, _p in a_out]}")
finally:
    lb.cliff_foot_floor_faces = _orig_faces
    lb.apply_cliff_foot_floor = _orig_apply

# 14 feedback：area_meta 缺失具名报错（旧口径静默只追加
#    areas 一侧制造失同步）
import feedback as fb  # noqa: E402

with tempfile.TemporaryDirectory() as td:
    Path(td, "x.resolved.json").write_text(json.dumps(
        {"mapName": "m", "verdicts": {"i1": {
            "verdict": "与图不符", "note": "广场"}}}),
        encoding="utf-8")
    Path(td, "x.surveypkg.json").write_text(json.dumps(
        {"mapName": "m", "items": [
            {"id": "i1", "lat": 0.0, "lon": 0.0,
             "type": "广场"}]}), encoding="utf-8")
    msg = raises_handoff(lambda: fb.apply_field_feedback(
        faces(1), [], {"road_meta": []}, [],
        lambda lat, lon: (0.0, 0.0), 100, 100, td))
check("feedback missing area_meta raises named",
      msg is not None and "area_meta" in msg, msg or "")

# 15 orienteering_map 配对入口（v6.66 item1b 路由站点）：
#    _append_pair 三形——strict 不变、prefix 补齐、meta
#    surplus 公告截除且面不截断/工序不放弃
import orienteering_map as omap  # noqa: E402

a2, m2 = omap._append_pair(faces(2), metas(2),
                           ("paved", box(100, 0, 105, 5)),
                           {"key": "new"}, "test-ormap-strict")
check("ormap _append_pair strict",
      len(a2) == len(m2) == 3 and m2[2]["key"] == "new")
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    a2, m2 = omap._append_pair(faces(3), metas(2),
                               ("paved", box(100, 0, 105, 5)),
                               {"key": "new"},
                               "test-ormap-prefix")
check("ormap _append_pair prefix pads",
      len(a2) == len(m2) == 4 and m2[2] is None
      and m2[3]["key"] == "new" and "补齐" in buf.getvalue())
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    a2, m2 = omap._append_pair(faces(2), metas(4),
                               ("paved", box(100, 0, 105, 5)),
                               {"key": "new"},
                               "test-ormap-surplus")
check("ormap _append_pair surplus announced, faces kept",
      len(a2) == len(m2) == 3 and m2[2]["key"] == "new"
      and "surplus" in buf.getvalue()
      and "面不截断" in buf.getvalue(),
      buf.getvalue().strip())

# 16 _resync_meta_len：pad / surplus / 回放只公告
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    m2 = omap._resync_meta_len(faces(3), metas(1),
                               "test-resync-pad")
check("ormap _resync_meta_len pads",
      len(m2) == 3 and m2[1] is None and m2[2] is None)
os.environ["ORIMAP_GOV_META_SYNC"] = "0"
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    m2 = omap._resync_meta_len(faces(3), metas(1),
                               "test-resync-replay")
os.environ.pop("ORIMAP_GOV_META_SYNC", None)
check("ormap _resync_meta_len replay announces only",
      len(m2) == 1 and "回放模式" in buf.getvalue())

# 17 NE 小场片/林分纠正形重建：meta 短时逐面遍历+
#    _meta_at 携带，尾面不被 zip 截断（核心回归形）
a_in, m_in = faces(4), metas(2)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    omap._pair_divergence_note(a_in, m_in, "test-ne-rebuild")
    rebuilt = [(face, omap._meta_at(m_in, i))
               for i, face in enumerate(a_in)]
check("rebuild carry keeps tail faces when meta short",
      len(rebuilt) == 4 and rebuilt[3][1] is None
      and rebuilt[0][1]["key"] == "k0"
      and "失同步" in buf.getvalue())

# 18 源码审计：orienteering_map.py 不得残留裸配对 zip
#    （三表 zip 须紧邻 check_pairing，见 access/转储处）
_src = (Path(__file__).resolve().parent.parent
        / "orienteering_map.py").read_text(encoding="utf-8")
_bare = [ln.strip() for ln in _src.splitlines()
         if not ln.strip().startswith("#")
         and ("zip(areas," in ln or "zip(org_meta" in ln
         or "zip(roads, org_meta" in ln
         or "zip(roads, road_plans" in ln
         or "zip(areas, area_meta" in ln)]
check("ormap no bare paired zip remains", not _bare,
      "; ".join(_bare))
check("ormap append sites use _append_pair",
      _src.count("= _append_pair(") >= 20,
      f"count {_src.count('= _append_pair(')}")
check("ormap paired consumers use governance.paired",
      _src.count("_gov.paired(") >= 12,
      f"count {_src.count('_gov.paired(')}")

# 19 access 筛段形（v6.66 验收）：road_meta surplus 时
#    边界 resync 公告截除、路不截断，筛段不整段跳过
_roads19 = [("path", [(0, 0), (10, 0)]),
            ("path", [(0, 5), (10, 5)])]
_rmeta19 = [{"access": "private"}, {"access": None},
            {"access": "no"}, {"access": "no"}]
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    _synced19 = omap._resync_meta_len(
        _roads19, _rmeta19, "test-access-resync",
        label="road_meta", unit="段")
check("access resync surplus meta, roads kept",
      len(_synced19) == 2
      and _synced19[0]["access"] == "private"
      and len(_roads19) == 2
      and "surplus 2" in buf.getvalue()
      and "road_meta" in buf.getvalue(),
      buf.getvalue().strip())

# 20 身份裁定优先切除（v6.66 验收 item33）：planting_bed
#    身份面压裁定 park 参照 → 参照内断言切除、参照外保留；
#    keep_slots 槽位不变（builtfix 口径）
_ref20 = box(0, 0, 20, 20)
_bed20 = box(5, -5, 25, 15)
_cut20, _st20 = omap._cut_faces_by_verdict_refs(
    [("planting_bed", _bed20), ("park", box(0, 0, 20, 20))],
    [_ref20], kinds=("park", "planting_bed", "green_ground"))
_bed20_out = [p for k, p in _cut20 if k == "planting_bed"]
check("verdict cut removes assertion inside ref",
      sum(p.intersection(_ref20).area
          for p in _bed20_out) == 0.0
      and abs(sum(p.area for p in _bed20_out)
              - (_bed20.area
                 - _bed20.intersection(_ref20).area)) < 1e-6
      and _st20["cut_faces"] == 2, str(_st20))
_cut20b, _st20b = omap._cut_faces_by_verdict_refs(
    [("garden", _ref20), ("planting_bed", _bed20)],
    [_ref20], kinds=omap._IDENTITY_ASSERT_KINDS,
    keep_slots=True)
check("verdict cut keep_slots preserves slots",
      len(_cut20b) == 2
      and _cut20b[1][1].intersection(_ref20).area == 0.0)

# 21 身份层落位口径（v6.66 验收 item33 第二轮）：逐条
#    裁定只切与 ruled_kind 矛盾的身份断言面；park 草坪
#    证据永不切（判级 ID_PARK/LAWN 本体，切掉判级把
#    裁定草坪改判 405/410）；ruled_kind 在断言家族内时
#    同 kind 保留、异 kind 让位
_faces21 = [("park", box(0, 0, 20, 20)),
            ("planting_bed", box(0, 0, 20, 20)),
            ("green_ground", box(0, 0, 20, 20))]
_out21, _st21 = omap._cut_identity_faces_by_verdicts(
    _faces21, [{"ruled_kind": "park", "geom_proj": _ref20}])
_areas21 = {}
for _k21, _p21 in _out21:
    _areas21[_k21] = _areas21.get(_k21, 0.0) + _p21.area
check("identity verdict cut keeps park lawn evidence",
      _areas21.get("park") == 400.0
      and _areas21.get("planting_bed", 0.0) == 0.0
      and _areas21.get("green_ground", 0.0) == 0.0,
      str(_areas21))
_out21b, _st21b = omap._cut_identity_faces_by_verdicts(
    _faces21,
    [{"ruled_kind": "garden_unconfirmed",
      "geom_proj": _ref20}])
_areas21b = {}
for _k21, _p21 in _out21b:
    _areas21b[_k21] = _areas21b.get(_k21, 0.0) + _p21.area
check("identity verdict cut unconfirmed keeps park, "
      "cuts bed/green assertions",
      _areas21b.get("park") == 400.0
      and _areas21b.get("planting_bed", 0.0) == 0.0
      and _areas21b.get("green_ground", 0.0) == 0.0,
      str(_areas21b))
_out21c, _st21c = omap._cut_identity_faces_by_verdicts(
    _faces21,
    [{"ruled_kind": "planting_bed", "geom_proj": _ref20}])
_areas21c = {}
for _k21, _p21 in _out21c:
    _areas21c[_k21] = _areas21c.get(_k21, 0.0) + _p21.area
check("identity verdict cut keeps ruled assert kind",
      _areas21c.get("planting_bed") == 400.0
      and _areas21c.get("green_ground", 0.0) == 0.0
      and _areas21c.get("park") == 400.0,
      str(_areas21c))

print()
if FAILS:
    print(f"FAIL {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
