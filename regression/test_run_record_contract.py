# -*- coding: utf-8 -*-
"""2026-12-26 借想法 B 回归：run.json 最小契约。

合成输入走最小路径：合法记录零错误；缺键/错类型/负面积/
负份额各自具名报错；可空字段 None 不报错；输入不被修改。
"""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from run_record_contract import validate_run_record


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


def valid():
    return {
        "decl_deg": 15.3327, "decl_src": "wmm",
        "decl_date": "2026-12-26",
        "decl_lock": {"applied": False},
        "lat": 49.24, "lon": -123.11, "scale": 4000,
        "style": "sprint", "hrdem_pinned": False,
        "hrdem_source": "live_select",
        "hrdem_assets": {"href": "x"},
        "integration_beds": {"n": 3, "area_m2": 120.0},
        "run_date": "2026-12-26",
        "evidence_coverage": {"campus_share": 0.01},
        "road_standard": {"light_m": 100.0},
        "delivery_gate": {
            "pass": False, "status": "FAIL",
            "failures": ["x"], "warnings": [],
            "metrics": {"unresolved_share": 0.14,
                        "pending_share": None,
                        "veg_produced_ratio": 0.22,
                        "green_accounts": {
                            "olive_520_union_m2": 3122.9}}},
        "lossless_proof": {"ok": True},
        "preview_tier": False,
    }


rec = valid()
before = copy.deepcopy(rec)
check("valid record passes", validate_run_record(rec) == [])
check("input untouched", rec == before)

r = valid(); del r["delivery_gate"]
check("missing key named",
      any("delivery_gate" in e
          for e in validate_run_record(r)))

r = valid(); r["hrdem_pinned"] = "yes"
check("wrong type named",
      any("hrdem_pinned" in e
          for e in validate_run_record(r)))

r = valid(); r["decl_deg"] = True
check("bool is not numeric decl",
      any("decl_deg" in e for e in validate_run_record(r)))

r = valid()
r["delivery_gate"]["metrics"]["green_accounts"][
    "olive_520_union_m2"] = -1.0
check("negative area named",
      any("negative area" in e
          for e in validate_run_record(r)))

r = valid()
r["delivery_gate"]["metrics"]["unresolved_share"] = -0.1
check("negative share named",
      any("unresolved_share" in e
          for e in validate_run_record(r)))

r = valid(); r["evidence_coverage"] = None
r["delivery_gate"] = None
check("nullable None ok", validate_run_record(r) == [])

r = valid(); del r["delivery_gate"]["metrics"]
check("gate missing metrics named",
      any("metrics" in e for e in validate_run_record(r)))
print("ALL PASS")
