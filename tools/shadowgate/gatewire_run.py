# -*- coding: utf-8 -*-
"""Gate wiring acceptance runner: A2 (positive control, strip2
ISL-03 outline with 5 known shadow wraps) then A1 (production
replay at final-shadowmap calibre: current ISL-03 outline must
get zero auto-fixes; full-map segment alarms reconciled against
the sweep ledger + V3 gate validation). Outputs under
gatewire-work/{a2,a1}/gate/ plus gatewire-work/acceptance.json.
A3 (byte-identical render) is run separately after this passes.
"""
import json
import os
import sys

import numpy as np
from shapely.geometry import LineString, Point

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "shadowgate"))

import sg_common as C
import sg_casters
import sg_wire as W

WORK = os.path.join(HERE, "gatewire-work")
ENG = C.ENG
acc = {}

# ---------------- A2: positive control ----------------
print("=== A2 positive control (strip2 ISL-03) ===", flush=True)
sc2 = json.load(open(os.path.join(HERE, "pristine-strip3",
                                  "queen-elizabeth-park.json")))
sc3 = json.load(open(os.path.join(
    ENG, "datasets/lot-steps/queen-elizabeth-park.json")))
ring2 = np.array(sc2["outline_stage"], float)
ring3 = np.array(sc3["outline_stage"], float)
casters2 = sg_casters.load_casters(
    extra_lamps=sc2["pits_light_squares"],
    extra_trees=sc2["trees_on_strip"])
a2_dir = os.path.join(WORK, "a2", "gate")
res2 = W.wire_chain(ring2, casters2, "ISL-03-strip2", a2_dir)
W.write_run_outputs(a2_dir, res2["alarms"], res2["autofix"],
                    res2["reals"], [res2["summary"]])
print("A2 summary:", json.dumps(res2["summary"]), flush=True)
for r in res2["autofix"]:
    print("  AUTOFIX", r["span_mid"], "exp_err", r["expected_error_m"],
          "annotation", r["annotation"], flush=True)
for r in res2["alarms"]:
    print("  ALARM", r["span_mid"], "|", r["reason"], flush=True)

SITES = {"L6 SE-cap lamp": (-7.0, -119.7),
         "L5 lamp cluster": (-22.0, -103.2),
         "T2 mid tree": (-30.0, -94.7),
         "NW lamp cluster": (-37.5, -86.7),
         "L1 apron lamp": (-43.4, -68.1)}
truth = LineString(np.vstack([ring3, ring3[0]]))
corr = res2["out_ring"]
corr_ls = LineString(np.vstack([corr, corr[0]]))
a2_sites = {}
for name, (E, N) in SITES.items():
    disc = Point(E, N).buffer(7.0)
    cp = [p for p in corr if disc.contains(Point(*p))]
    tp = [p for p in ring3 if disc.contains(Point(*p))]
    d1 = max((truth.distance(Point(*p)) for p in cp), default=None)
    d2 = max((corr_ls.distance(Point(*p)) for p in tp), default=None)
    conf_here = [r for r in res2["autofix"]
                 if r["autofix_applied"] and np.hypot(
                     r["span_mid"][0] - E, r["span_mid"][1] - N) <= 3.0]
    a2_sites[name] = dict(
        dev_corr_to_truth=None if d1 is None else round(float(d1), 3),
        dev_truth_to_corr=None if d2 is None else round(float(d2), 3),
        autofix_at_site=len(conf_here))
    print(f"  site {name}: corr->truth {a2_sites[name]['dev_corr_to_truth']}"
          f" truth->corr {a2_sites[name]['dev_truth_to_corr']}"
          f" autofix {len(conf_here)}", flush=True)
acc["A2"] = dict(summary=res2["summary"], sites=a2_sites,
                 annotations=[r["annotation"] for r in res2["autofix"]
                              if r["autofix_applied"]])

# ---------------- A1: production replay ----------------
print("=== A1 production replay ===", flush=True)
casters3 = sg_casters.load_casters(
    extra_lamps=sc3["pits_light_squares"],
    extra_trees=sc3["trees_on_strip"])
a1_dir = os.path.join(WORK, "a1", "gate")
res1 = W.wire_chain(ring3, casters3, "ISL-03-current", a1_dir)
print("A1 chain summary:", json.dumps(res1["summary"]), flush=True)
same = (len(res1["out_ring"]) == len(ring3)
        and np.allclose(res1["out_ring"], ring3, atol=0, rtol=0))
print("A1 chain outline identical to input:", same, flush=True)

segs_all = json.load(open(os.path.join(HERE, "shadowmap-work",
                                       "segments.json")))
segs_in = [s for s in segs_all if s["set"] != "stairways"]
casters_full = sg_casters.load_casters()
records, alarms, reals, seg_summary = W.wire_segments(
    segs_in, casters_full)
print("A1 segment summary:", json.dumps(seg_summary), flush=True)

pe = json.load(open(os.path.join(
    ENG, "datasets/platform-edges/queen-elizabeth-park.json")))
extra = dict(
    chain_outline_identical=bool(same),
    excluded=[
        dict(what="stairways segments", count=4,
             source="las-mixed",
             reason="not a brightness-traced outline (LAS levels "
                    "+ ortho stripe direction centreline)"),
        dict(what="platform-edges lines",
             count=len(pe.get("lines", [])), source="las",
             reason="LAS-positioned lines, not brightness-traced"),
        dict(what="engine-runtime ISL-04..07 island outlines",
             count=None, source="osm",
             reason="OSM divider geometry - excluded by rule 3 "
                    "(not sidecar outlines; registered for "
                    "completeness)")])
W.write_run_outputs(a1_dir, res1["alarms"] + alarms,
                    res1["autofix"], res1["reals"] + reals,
                    [res1["summary"], seg_summary], extra=extra)
acc["A1"] = dict(chain=res1["summary"], segments=seg_summary,
                 outline_identical=bool(same), extra=extra)
json.dump(acc, open(os.path.join(WORK, "acceptance.json"), "w"),
          indent=1, default=str)
print("saved gatewire-work/acceptance.json", flush=True)
