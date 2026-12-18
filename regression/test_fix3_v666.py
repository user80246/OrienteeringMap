# -*- coding: utf-8 -*-
"""v6.66 fix3 回归（合成用例，无渲染）。

覆盖：1 页脚比例尺保留区（含 300 m 标签）多纸宽不压条/
不裁切/阅读序；2 回退账图框裁剪＋框外单列＋对账；
3 五账完整性（真零 0.0＋basis、线墨残留 None 具名）；
4 无身份归因合计＝头条（other/unattributed）；5 正射
措辞与实际输入一致；6 核勘项缺 reason 不杀清单/质检；
7 406 候选输入状态四态可达且可分；
8 收尾一致性（终局残留日志 None＋basis、页脚试运行措辞统一）。
运行：python regression/test_fix3_v666.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import box

import generalisation as gen
import ground_identity as gi
import orienteering_map as om

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


FRAME = box(-500, -500, 500, 500)   # 1.0M m²

# ---- 1. 页脚保留区 ----
measure = lambda t, fs: len(t) * fs * 0.16  # noqa: E731
lines = [
    "Training map - auto-generated, not field-checked. "
    "Data: (c) OpenStreetMap contributors (ODbL); "
    "elevation: HRDEM (NRCan LiDAR DTM, Open Government "
    "Licence - Canada). Elevation grade: competition "
    "(1 m DTM). Spec: ISSprOM 2019-2 (simplified).",
    "Unresolved areas: 9 faces / 1268.8 m2 pending "
    "verification.",
    "Vegetation grading: local fallback (canopy + OSM); "
    "ortho identity unavailable (coverage 0%, not used); "
    "QE reference grid does not cover this frame. Pale "
    "blue = pending survey. 406 candidates: none "
    "evaluated - no candidate inputs.",
    "Delivery gate: FAIL (unidentified ground 13.9% > "
    "10%) - working map, not for competition. "
    "Thresholds trial."]
for W in (144, 180, 254, 320):
    lay = om._footer_layout(lines, W, 335, measure,
                            bar_right_mm=73)  # 含标签右端
    above = [(t, fs, b) for t, fs, b in lay if b > 3.01]
    check(f"footer W{W} above-bottom rows clear bar zone",
          all(0.99 * W - measure(t, fs) >= 75 - 0.01
              for t, fs, _b in above))
    check(f"footer W{W} no left clipping",
          all(0.99 * W - measure(t, fs) >= 2.5 - 0.01
              for t, fs, _b in lay))
    check(f"footer W{W} top baseline below frame",
          max(b for _t, _fs, b in lay) <= 10.6 + 1e-9)
    by_base = sorted(lay, key=lambda x: -x[2])
    joined = " ".join(t for t, _fs, _b in by_base)
    check(f"footer W{W} reading order preserved",
          joined.index("Delivery gate")
          < joined.index("Vegetation grading")
          < joined.index("Unresolved areas")
          < joined.index("Training map")
          and joined.index("ortho identity unavailable")
          < joined.index("no candidate inputs"))
# 旧版兼容：QE 两行、次行不进保留区 → 旧基线
lay_qe = om._footer_layout(
    ["main line", "Unresolved areas: 3 faces pending."],
    289, 335, measure, bar_right_mm=73)
check("footer QE legacy baselines unchanged",
      len(lay_qe) == 2 and lay_qe[0][1] == 7.0
      and abs(lay_qe[1][2] - lay_qe[0][2] - 3.2) < 1e-9)
# 次行长到进保留区 → 不走旧版、上行避让
lay_long = om._footer_layout(
    ["main", "word " * 60], 254, 335, measure,
    bar_right_mm=73)
check("footer long second line avoids bar zone",
      all(0.99 * 254 - measure(t, fs) >= 75 - 0.01
          for t, fs, b in lay_long if b > 3.01))
_src = open(os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "orienteering_map.py"),
    encoding="utf-8").read()
check("footer caller reserves 300 m label half width",
      '_measure_footer("300 m", 7) / 2.0' in _src)

# ---- 2. 回退账裁剪＋对账 ----
huge = box(-10000, -10000, 10000, 10000)
_a, _c, st_lawn = gi.local_fallback_grading(
    [("park", huge), ("forest", box(-500, -500, 0, 500))],
    [], FRAME, 5000)
a2, _c, st = gi.local_fallback_grading(
    [("forest_unknown", huge),
     ("forest_unknown", box(2000, 2000, 3000, 3000))],
    [], FRAME, 5000)
check("fallback lawn->402 area frame-clipped",
      st_lawn["lawn_to_402_faces"] == 1
      and st_lawn["lawn_to_402_m2"] == 1000000.0)
check("fallback unknown->pending area frame-clipped",
      st["unknown_to_pending_faces"] == 1
      and st["unknown_to_pending_m2"] == 1000000.0
      and st["unknown_to_pending_faces_out_of_frame"] == 1)
check("fallback areas never exceed frame",
      all(v <= 1000000.0 for k, v in st.items()
          if k.endswith("_m2") and isinstance(v, float)))
m_recon = gi.gate_metrics(
    [("veg_pending", box(0, 0, 100, 100)),
     ("open", box(-500, -500, 500, 0))],
    [], [], None, FRAME,
    evidence={"grading_status": "absent",
              "fallback_applied": True,
              "fallback_stats": st})
rec = m_recon["fallback_reconciliation"]
check("fallback vs final pending counts reconciled",
      rec["fallback_unknown_to_pending_faces"] == 1
      and rec["final_veg_pending_object_ids"] == 1
      and rec["fallback_faces_out_of_frame"] >= 1
      and "not expected to match" in rec["explanation"])

# ---- 3. 五账完整性 ----
m0 = gi.gate_metrics(
    [("open", FRAME)], [], [], None, FRAME,
    fusion={"seam_m": 0.0, "alarm": False,
            "proxy": "pre-draw seam only"},
    evidence={"grading_status": "present"})
acc = m0["accounts"]
check("classification_pending true zero with basis",
      acc["classification_pending"]["share"] == 0.0
      and acc["classification_pending"]["area_m2"] == 0.0
      and "measured zero" in
      acc["classification_pending"]["basis"])
check("rendering_residue true zero with basis",
      acc["rendering_residue"]["share"] == 0.0
      and acc["rendering_residue"]["area_m2"] == 0.0
      and "measured zero" in acc["rendering_residue"]["basis"])
check("all five accounts have share/area/basis",
      all("share" in v and "area_m2" in v and v.get("basis")
          for v in acc.values()))
m_ink = gi.gate_metrics(
    [("open", FRAME)], [], [], None, FRAME,
    fusion={"deep_ink_m": 12.0, "junction_ink_m": 0.0,
            "seam_m": 3.0, "mouth_closed_n": 1,
            "alarm": True},
    evidence={"grading_status": "present"})
rr = m_ink["accounts"]["rendering_residue"]
check("rendering residue line ink None with named basis",
      rr["share"] is None and "unmeasurable" in rr["basis"]
      and rr["lengths_m"]["deep_ink_m"] == 12.0)
check("rendering residue no audit None with named basis",
      gi.rendering_residue_account(None)["share"] is None
      and "not run" in
      gi.rendering_residue_account(None)["basis"])

# ---- 4. 无身份归因合计 ----
audit = gi.unidentified_ground_audit(
    [("open", box(-500, -500, 0, 500)),
     ("campus", box(0, -500, 250, 500)),
     ("construction", box(0, -500, 250, 500))],
    [], [], None, FRAME)
by = audit["by_white_kind"]
check("unidentified attribution sums to headline",
      abs(sum(by.values()) - audit["area_m2"]) < 0.05
      and audit["area_m2"] == 500000.0)
check("unidentified other/unattributed named",
      by.get("other/unattributed") == 250000.0
      and by.get("campus") == 250000.0)

# ---- 5. 正射措辞诚实 ----
ev_absent = {"ortho_share": 0.0, "ortho_status": "absent",
             "canopy_extent_share": 0.139,
             "lowband_status": "absent",
             "fallback_stats": {
                 "candidate_406_input_state":
                     "no_candidate_inputs_no_green_ground",
                 "candidate_406_inputs":
                     {"signal_fn_present": False}}}
note = gi.fallback_note_en(ev_absent)
check("fallback note omits absent ortho identity",
      "canopy + OSM" in note
      and "canopy + ortho identity" not in note
      and "ortho identity unavailable (coverage 0%, "
          "not used)" in note)
ev_present = dict(ev_absent, ortho_share=0.98,
                  ortho_status="present")
check("fallback note includes present ortho identity",
      "ortho identity" in gi.fallback_note_en(ev_present)
      and "unavailable" not in
      gi.fallback_note_en(ev_present))
check("fallback failed note does not claim fallback",
      "local fallback failed" in
      gi.fallback_note_en(ev_absent, applied=False))

# ---- 6. 核勘缺字段不杀清单 ----
items = [{"type": "短台地唇段（待实勘）", "lat": 49.25,
          "lon": -123.12, "grade": "未落图",
          "area_m2": 0, "confidence": "low",
          "priority": "普通", "evidence": "唇段长 1.5 m"}]
with tempfile.TemporaryDirectory() as td:
    sp, sj = gen.write_survey(
        os.path.join(td, "x-survey"), items,
        {"small_canopy_faces": 0,
         "small_canopy_area_m2": 0},
        {"title": "t", "lat": 49.25, "lon": -123.12,
         "scale": 5000, "date": "2026-12-16"})
    txt = open(sp, encoding="utf-8").read()
    tp = gen.write_survey_table(
        os.path.join(td, "x-survey-table"), items,
        {"small_canopy_faces": 0,
         "small_canopy_area_m2": 0},
        {"title": "t", "lat": 49.25, "lon": -123.12,
         "scale": 5000, "date": "2026-12-16"})
    check("survey generates despite missing reason",
          "待核实" in txt and "原项未给待核实说明" in txt
          and os.path.exists(tp))
check("survey filled fields marked",
      items[0].get("_fields_filled")
      and "reason" in items[0]["_fields_filled"])
check("survey and QC failure paths separate in source",
      "核勘清单生成失败" in _src
      and "地图质检生成失败" in _src
      and "核勘清单/地图质检生成失败" not in _src)

# ---- 7. 406 候选输入四态 ----
def _state(areas, signal_fn=None):
    _a, _c, _st = gi.local_fallback_grading(
        areas, [], FRAME, 5000, signal_fn=signal_fn)
    return _st

st_none = _state([("forest_unknown", box(0, 0, 50, 50))])
check("406 no green_ground = no candidate inputs",
      st_none["candidate_406_input_state"]
      == "no_candidate_inputs_no_green_ground"
      and st_none["candidate_406_inputs"]
      ["green_ground_faces"] == 0)
st_nosig = _state([("green_ground", box(0, 0, 50, 50))])
check("406 green without shrub source = no inputs",
      st_nosig["candidate_406_input_state"]
      == "no_candidate_inputs_no_shrub_signal")
st_eval = _state([("green_ground", box(0, 0, 50, 50)),
                  ("veg_slow", box(200, 200, 250, 250))])
check("406 evaluated none distinct from no inputs",
      st_eval["candidate_406_input_state"]
      == "candidates_evaluated_none"
      and st_eval["candidate_406_inputs"]
      ["evaluated_faces"] == 1
      and st_eval["candidate_406_faces"] == 0)
st_found = _state([("green_ground", box(0, 0, 50, 50)),
                   ("veg_slow", box(0, 0, 50, 50))])
check("406 mechanism reachable outside QE (synthetic)",
      st_found["candidate_406_input_state"]
      == "candidates_found"
      and st_found["candidate_406_faces"] == 1
      and st_found["candidate_406_m2"] == 2500.0)
st_unmeas = _state([("green_ground", box(0, 0, 50, 50))],
                   signal_fn=lambda p: None)
check("406 signal unmeasurable distinct state",
      st_unmeas["candidate_406_input_state"]
      == "no_candidate_inputs_signal_unmeasurable")
check("406 state wording distinct en/zh",
      "none evaluated - no candidate inputs" in
      gi.CANDIDATE_406_STATE_EN[
          "no_candidate_inputs_no_green_ground"]
      and "evaluated, none" in
      gi.CANDIDATE_406_STATE_EN["candidates_evaluated_none"]
      and "无候选输入" in gi.CANDIDATE_406_STATE_ZH[
          "no_candidate_inputs_no_green_ground"])

# ---- 8. 收尾一致性（r3 后小修，无几何变化）----
# (a) share=None 日志呈现必须带具名 basis，不得印 0.0
_rr_none = dict(rr, basis=rr["basis"]
                + " (post-draw final fusion)")
_fmt = gi.format_account_share(_rr_none)
check("log residue None prints same named basis as run.json",
      _fmt.startswith("None（basis: unmeasurable")
      and "(post-draw final fusion)" in _fmt
      and "0.0" not in _fmt.split("basis:")[0])
check("log residue true zero stays 0.0",
      gi.format_account_share(
          acc["rendering_residue"]) == "0.0")
check("five-account log uses format_account_share",
      "_gi_fin.format_account_share(_v)" in _src
      and "交付门五账终局渲染残留：share=" in _src
      and "_gi_gate2.format_account_share(_rr2)" in _src)
# (b) 页脚交付门措辞统一含 Thresholds trial （试运行）
_fus_only = gi.gate_footer_note_with_fusion(None, True)
check("footer fusion-only FAIL has thresholds-trial wording",
      _fus_only == "Delivery gate: FAIL (road-platform "
      "fusion residual) - working map, not for "
      "competition. Thresholds trial （试运行）.")
_pre = ("Delivery gate: FAIL (unidentified ground 14.0% "
        "> 10%) - working map, not for competition. "
        "Thresholds trial （试运行）.")
_merged = gi.gate_footer_note_with_fusion(_pre, True)
check("footer merged reasons keep one thresholds-trial",
      "unidentified ground 14.0% > 10%; road-platform "
      "fusion residual) - working map" in _merged
      and _merged.count("Thresholds trial") == 1)
check("footer PASS stays silent, no-alarm note unchanged",
      gi.gate_footer_note_with_fusion(None, False) is None
      and gi.gate_footer_note_with_fusion(_pre, False)
      == _pre)
check("footer caller uses unified helper",
      "gate_footer_note_with_fusion(" in _src)

print(f"== fix3: {sum(1 for _n, ok in PASS if ok)}"
      f"/{len(PASS)} PASS ==")
sys.exit(0 if all(ok for _n, ok in PASS) else 1)
