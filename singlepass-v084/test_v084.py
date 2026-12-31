"""GPT V01-V14 回归（v0.8.1）。抽取 main 前定义执行，
不跑整管线。"""
import os, sys, math
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "pipeline_v084.py")).read()
ns = {"__name__": "v084_defs"}
exec(src[:src.index("\ndef main():")], ns)
dec = ns["internal_veg_decision"]; isl = ns["island520_decision"]
g410 = ns["guard410_decision"]; mk = ns["mkface"]
part = ns["single_pass_partition"]; alarm = ns["render_overpaint_alarm"]
from shapely.geometry import box
frame = box(-100, -100, 100, 100)
results = []
def check(name, cond):
    results.append((name, bool(cond)))
    assert cond, name

check("V01 veg31 pavedNone pending",
      dec(0.31, None)["decision"] == "identity_pending")
check("V02 veg30 paved20 green",
      dec(0.30, 0.20, True, 1.0, 0.0)["decision"] == "green_identity")
check("V03 veg29.9 reject",
      dec(0.299, 0.0, True, 1.0, 0.0)["decision"] == "reject")
check("V04 veg30 paved70 reject",
      dec(0.30, 0.70, True, 1.0, 0.0)["decision"] == "reject")
check("V05 island internal paved70 not520",
      isl(100, 0.6, 0.30, 0.70, 0.0, 0.0, 1.0, 0.0)["decision"] != "island520")
check("V06 island good 520",
      isl(100, 0.6, 0.55, 0.05, 0.0, 0.0, 1.0, 0.0)["decision"] == "island520")
# V07 低带缺失：身份面保留 green/confirmed，等级 pending
f = mk("veg_pending", box(0, 0, 50, 50), 100, "green_identity_layer",
       ground_identity="green", identity_status="confirmed",
       runnability_status="pending_grade")
check("V07 identity retained grade pending",
      f["ground_identity"] == "green"
      and f["identity_status"] == "confirmed"
      and f["runnability_status"] == "pending_grade")
check("V08 canopy over hard ground not green",
      dec(0.90, 0.80, True, 1.0, 0.0)["decision"] == "reject")
# V09 绿与路相交：冲突入账 lost_to，不静默丢失
faces = [mk("paved", box(0, 0, 20, 20), 300, "t"),
         mk("veg_walk", box(10, 0, 30, 20), 200, "t")]
out, st = part(faces, frame)
led = {r["kind"]: r for r in st["face_ledger"]}
check("V09 conflict in ledger",
      led["veg_walk"]["lost_to"].get("paved", 0) > 0
      and st["final_claimed_area_m2"] > 0)
# V10 相邻不重叠不误判
faces = [mk("veg_walk", box(0, 0, 10, 10), 200, "t"),
         mk("paved", box(10, 0, 20, 10), 300, "t")]
out, st = part(faces, frame)
check("V10 adjacent no overlap",
      abs(st["final_geometry_overlap_m2"]) < 0.01
      and abs(st["final_claimed_area_m2"] - 200) < 0.1)
# V11 真重叠正确差分并记损失
faces = [mk("paved", box(0, 0, 10, 10), 300, "t"),
         mk("veg_walk", box(5, 0, 15, 10), 200, "t")]
out, st = part(faces, frame)
ka = st["kind_area_m2"]
check("V11 overlap differenced",
      abs(ka.get("paved", 0) - 100) < 0.1
      and abs(ka.get("veg_walk", 0) - 50) < 0.1)
check("V12 c3 abnormal cap408",
      all(g410(v, True) == "cap408" for v in
          (None, float("nan"), float("inf"), float("-inf"), 1.5, -0.1))
      and g410(0.2, True) == "keep410"
      and g410(0.2, False) == "not_applied_no_c3")
check("V13 paleblue over green alarm",
      alarm({"paleblue": {(1, 1)}, "green": {(1, 1)}})["alarm"]
      and not alarm({"paleblue": {(1, 1)},
                     "green": {(2, 2)}})["alarm"])
# V14 520 优先于 provisional，分别记账
faces = [mk("garden", box(0, 0, 10, 10), 300, "island520",
            ground_identity="green", identity_status="confirmed",
            runnability_status="restricted_520"),
         mk("forest_provisional", box(5, 0, 15, 10), 100, "t")]
out, st = part(faces, frame)
ka = st["kind_area_m2"]
check("V14 520 priority",
      abs(ka.get("garden", 0) - 100) < 0.1
      and abs(ka.get("forest_provisional", 0) - 50) < 0.1)
# v0.8.2 新增
check("V15 coverage None pending",
      dec(0.50, 0.10)["decision"] == "identity_pending"
      and dec(0.50, 0.10, True, None)["decision"] == "identity_pending"
      and dec(0.50, 0.10, True, 0.49)["decision"] == "identity_pending"
      and dec(0.50, 0.10, True, 0.50, 0.0)["decision"] == "identity_pending")
check("V16 island coverage None not520",
      isl(100, 0.6, 0.55, 0.05)["decision"] != "island520")
# pending 终局输出不被 park/campus 容器底吞，地面证据优先
faces = [mk("park", box(0, 0, 40, 40), 0, "organize"),
         mk("campus", box(0, 0, 40, 40), 0, "organize"),
         mk("paved", box(30, 0, 40, 40), 300, "t"),
         mk("veg_pending", box(0, 0, 40, 40), 100,
            "green_identity_pending", ground_identity="pending",
            identity_status="pending", runnability_status="pending")]
out, st = part(faces, frame)
ka = st["kind_area_m2"]
led = [r for r in st["face_ledger"]
       if r["source"] == "green_identity_pending"][0]
check("V17 pending final output not swallowed",
      abs(ka.get("veg_pending", 0) - 1200) < 0.1
      and abs(ka.get("paved", 0) - 400) < 0.1
      and led["ground_identity"] == "pending"
      and led["lost_to"].get("paved", 0) > 0)
check("V18 initial claimed union renamed no negative overlap",
      "initial_claimed_union_area_m2" in st
      and "initial_claimed_area_m2" not in st
      and st["final_geometry_overlap_m2"] >= -0.001
      and abs(st["final_geometry_overlap_raw_m2"]
              - st["final_geometry_overlap_m2"]) < 0.001)

# GPT Patch1-4 新增 V19-V22
recon = ns["reconcile_nested_decisions"]
signed = ns["signed_ledger_residual"]
audit = ns["audit_pending_destinations"]
check("V19 UNK69 pending not green",
      dec(0.31, 0.0, True, 1.0, 0.69)["decision"] == "identity_pending"
      and dec(0.31, 0.0, True, 1.0, None)["decision"] == "identity_pending"
      and dec(0.31, 0.0, True, 1.0, 0.20)["decision"] == "green_identity"
      and isl(100,0.6,0.55,0.05,0.0,0.0,1.0,0.69)["decision"] != "island520")
_r = recon([box(0,0,20,20)], [box(10,0,30,20)], [box(0,30,10,40)])
check("V20 nested conflict green->pending",
      abs(_r["stats"]["decision_conflict_m2"]-200)<0.1
      and abs(_r["green"].area-200)<0.1
      and abs(_r["pending"].area-400)<0.1)
_l = signed(100.0, 130.0)
check("V21 signed residual overclaim exposed",
      _l["unclaimed_m2"]==-30.0 and _l["overclaim_m2"]==30.0
      and not _l["ledger_closed"] and _l["ledger_status"]=="FAIL_OVERCLAIM"
      and signed(100.0,90.0)["unclaimed_m2"]==10.0)
_a = audit(box(0,0,40,40),
           [("veg_pending",box(0,0,20,40)),("paved",box(20,0,30,40)),
            ("veg_walk",box(30,0,40,20))])
check("V22 pending four-way destination closure",
      abs(_a["candidate_union_m2"]-1600)<0.1
      and abs(_a["kept_m2"]-800)<0.1
      and abs(_a["lost_ground_m2"]-400)<0.1
      and abs(_a["lost_other_m2"]-200)<0.1
      and abs(_a["unclaimed_m2"]-200)<0.1
      and abs(_a["closure_delta_m2"])<=1.0
      and _a["accounting_closure_status"]=="PASS"
      and _a["identity_preservation_status"]=="FAIL"
      and _a["status"]=="FAIL"
      and _a["kept_split_m2"]["paved"]==400.0)

# v0.8.4 V23-V36 (GPT 复审清单)
cross = ns["cross_resolve_unk"]; indep = ns["independent_ledger"]
bounds = ns["missing_evidence_bounds"]
check("V23 UNK within cap but Pmax over -> pending",
      dec(0.50,0.19,True,1.0,0.19)["decision"]=="identity_pending")
check("V24 veg below but Vmax could pass -> pending not reject",
      dec(0.25,0.10,True,1.0,0.15)["decision"]=="identity_pending"
      and dec(0.10,0.10,True,1.0,0.05)["decision"]=="reject")
check("V25 coverage+UNK jointly insufficient; cross resolves",
      dec(0.60,0.05,True,0.50,0.10)["decision"]=="identity_pending"
      and dec(0.31,0.0,True,1.0,0.69,
              cross=cross(1000,0.69,1.0,official_soft_share=0.69)
              )["decision"]=="green_identity"
      and dec(0.31,0.0,True,1.0,0.69,
              cross=cross(1000,0.69,1.0,lidar_lb_share=0.10,
                          lidar_has_data=True)
              )["decision"]=="identity_pending")
check("V26 shares inconsistent/NaN pending",
      dec(0.80,0.10,True,1.0,0.50)["decision"]=="identity_pending"
      and dec(float("nan"),0.0,True,1.0,0.0)["decision"]=="identity_pending"
      and dec(0.5,0.1,True,1.0,1.5)["decision"]=="identity_pending")
_r2 = recon([box(0,0,20,20)],[box(10,0,30,20)],[box(0,30,10,40)],
            [box(15,0,35,20)])
check("V27 nested green/pending/island multi conflict",
      abs(_r2["stats"]["island_conflict_m2"]-300)<0.1
      and abs(_r2["island"].area-100)<0.1
      and _r2["pending"].area>=400)
check("V28 field-verified 520 not vetoed by UNK",
      isl(100,0.6,0.55,0.05,0.0,0.0,1.0,0.69,
          restriction_evidence="field_verified")["decision"]=="island520")
check("V29 ring-only evidence not auto 520 under UNK",
      isl(100,0.6,0.55,0.05,0.0,0.0,1.0,0.69)["decision"]!="island520"
      and isl(100,0.6,0.55,0.05,None,float("nan"),1.0,0.0
              )["decision"]!="island520")
_a2 = audit(box(0,0,10,10),[("veg_walk",box(0,0,10,10))])
_a3 = audit(box(0,0,10,10),[("park",box(0,0,10,10))])
check("V30 pending->true green/default base illegal FAIL",
      _a2["status"]=="FAIL" and _a3["status"]=="FAIL"
      and _a2["accounting_closure_status"]=="PASS")
_a4 = audit(box(0,0,10,10),[])
check("V31 pending fully unclaimed FAIL",
      _a4["status"]=="FAIL" and abs(_a4["unclaimed_m2"]-100)<0.1)
_i = indep(box(0,0,10,10),{"veg_pending":[box(0,0,10,10)],
                           "paved":[box(0,0,5,10)]})
check("V32 independent ledger overlap exposed",
      abs(_i["overlap_m2"]-50)<0.1 and not _i["ledger_closed"]
      and indep(box(0,0,10,10),
                {"veg_pending":[box(0,0,10,10)]})["ledger_closed"])
faces=[mk("veg_pending",box(0,0,10,10),100,"green_identity_pending",
          ground_identity="pending",identity_status="pending",
          runnability_status="pending")]
out,st=part(faces,frame)
check("V33 final fragment identity in face ledger",
      st["face_ledger"][0]["ground_identity"]=="pending"
      and st["face_ledger"][0]["face_id"]
      and abs(st["face_ledger"][0]["kept_m2"]-100)<0.1)
_i2 = indep(box(0,0,20,10),{"veg_pending":[box(0,0,10,10)],
                            "paved":[box(10,0,20,10)]})
check("V34 row/union/pool ledger levels",
      _i2["ledger_closed"] and abs(_i2["claimed_union_m2"]-200)<0.1
      and abs(_i2["closure_delta_m2"])<0.01)
check("V35 confirmed405 geometry zero assertion basis",
      sum(p.area for k,p in out if k=="forest")==0.0)
check("V36 no c3 guard410 named not silent pass",
      g410(0.2,False)=="not_applied_no_c3")

for n, ok in results:
    print(("PASS " if ok else "FAIL ") + n)
print(f"V01-V36: {sum(o for _, o in results)}/{len(results)} PASS")
