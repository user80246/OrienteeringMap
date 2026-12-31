"""GPT V01-V14 回归（v0.8.1）。抽取 main 前定义执行，
不跑整管线。"""
import os, sys, math
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "pipeline_v082.py")).read()
ns = {"__name__": "v082_defs"}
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
      dec(0.30, 0.20, True, 1.0)["decision"] == "green_identity")
check("V03 veg29.9 reject",
      dec(0.299, 0.0, True, 1.0)["decision"] == "reject")
check("V04 veg30 paved70 reject",
      dec(0.30, 0.70, True, 1.0)["decision"] == "reject")
check("V05 island internal paved70 not520",
      isl(100, 0.6, 0.30, 0.70, 0.0, 0.0, 1.0)["decision"] != "island520")
check("V06 island good 520",
      isl(100, 0.6, 0.55, 0.05, 0.0, 0.0, 1.0)["decision"] == "island520")
# V07 低带缺失：身份面保留 green/confirmed，等级 pending
f = mk("veg_pending", box(0, 0, 50, 50), 100, "green_identity_layer",
       ground_identity="green", identity_status="confirmed",
       runnability_status="pending_grade")
check("V07 identity retained grade pending",
      f["ground_identity"] == "green"
      and f["identity_status"] == "confirmed"
      and f["runnability_status"] == "pending_grade")
check("V08 canopy over hard ground not green",
      dec(0.90, 0.80, True, 1.0)["decision"] == "reject")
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
      and dec(0.50, 0.10, True, 0.50)["decision"] == "green_identity")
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
for n, ok in results:
    print(("PASS " if ok else "FAIL ") + n)
print(f"V01-V18: {sum(o for _, o in results)}/{len(results)} PASS")
