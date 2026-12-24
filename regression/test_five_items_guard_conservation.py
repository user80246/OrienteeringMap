# -*- coding: utf-8 -*-
"""五项清单回归（2026-12-23）：410守卫未应用标注 +
overlap守恒预算（数量/面积分离、双向、互斥归因）。

运行：python regression/test_five_items_guard_conservation.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import numpy as np
from shapely.geometry import box
import grading_chain as gc
import ground_identity as gi

def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra)
    assert cond, name

def main():
    # 1a 有 c3：守卫应用、无佐证降级
    st = gc.guard410_status("c3")
    check("c3 guard applied", st["guard_applied"]
          and not st["guard_not_applied"])
    code, down = gc.code_from_share(
        np.array([0.55, 0.55]), np.array([0.25, 0.02]))
    check("c3 downgrades uncorroborated 410",
          code[0] == 10 and code[1] == 8 and down[1])
    # 1b 无 c3：显式 guard_not_applied + 原因 + 范围
    st = gc.guard410_status("height_band_c3eq_no_c3_data")
    check("no-c3 guard_not_applied named",
          st["guard_not_applied"] and not st["guard_applied"]
          and "no_c3" in st["guard_not_applied_reason"]
          and "UBC" in st["guard_scope"])
    # 无 c3 换算永不降级这一事实本身（标注的依据）
    share, caliber = gc.share_c3eq(
        None, np.array([320.0]), np.array([1000.0]))
    check("hb conversion at 410 trigger >> 0.10",
          caliber != "c3" and share[0] > 0.25, share)
    code, down = gc.code_from_share(
        np.array([0.32 + 1e-9]), share)
    check("no-c3 guard indeed never downgrades",
          code[0] == 10 and not down[0])

    # 2a 预算=实际面积+小容差，面数不进预算
    check("budget uses area not count",
          gi.conservation_budget(12.5, 0.5) == 13.5)
    # 2b 双向：负超、正超都失败，界内通过
    check("delta within budget ok",
          gi.conservation_ok(-13.5, 12.5, 0.5)
          and gi.conservation_ok(13.5, 12.5, 0.5))
    check("negative over-budget fails",
          not gi.conservation_ok(-100.0, 12.5, 0.5))
    check("positive over-budget fails",
          not gi.conservation_ok(100.0, 12.5, 0.5))
    # 旧口径反例：3519面、实际面积假设167量级时
    # delta=-167 在新预算内、-4000 旧预算放行新预算拦截
    check("old count-budget hole closed",
          not gi.conservation_ok(-4000.0, 167.0, 1.0))

    # 2c 集成：碎片数量/面积分列、triple_or_more字段、
    # hidden_by_claimant 互斥（归因和<=hidden+容差）
    areas = [("veg_walk", box(0, 0, 100, 100)),
             ("veg_walk", box(50, 0, 150, 100)),
             ("open", box(0, 0, 200, 100)),
             ("veg_pending", box(25, 25, 75, 75)),
             ("open", box(199.5, 0, 200, 0.5))]  # 碎片
    a, c, stats = gi.final_exclusive_partition(
        areas, [], buildings=[box(180, 0, 200, 100)],
        frame_poly=box(0, 0, 200, 100))
    cons = stats["conservation"]; print(cons)
    check("conservation ok synthetic", cons["ok"])
    check("sliver count/area separate fields",
          "faces_dropped_sliver_count" in cons
          and "faces_dropped_sliver_area_m2" in cons
          and cons["sliver_budget_m2"]
          <= cons["faces_dropped_sliver_area_m2"] + 1.001)
    check("triple_or_more field renamed",
          cons["triple_or_more_overlap_m2"] > 0
          and "triple_plus_overlap_m2" not in cons)
    for k, m in stats["kind_claim_matrix"].items():
        ssum = sum(m["hidden_by_claimant"].values())
        check(f"hidden attribution exclusive {k}",
              ssum <= m["hidden_cut_m2"] + 1.0,
              (ssum, m["hidden_cut_m2"],
               m["hidden_by_claimant"]))
        # GPT第三轮P0-3：hidden>0.5 必须具名归因，
        # 空字典不得过关，归因和须解释去向（容差1.0）
        if m["hidden_cut_m2"] > 0.5:
            check(f"hidden>0.5 named claimant {k}",
                  bool(m["hidden_by_claimant"])
                  and ssum >= m["hidden_cut_m2"] - 1.0,
                  (ssum, m["hidden_cut_m2"],
                   m["hidden_by_claimant"]))
    # P0-3探针：hidden=0.6拆两 claimant 各0.3，
    # 旧0.5阈值下归因表为空；新阈值须两项都具名
    a3, c3_, st3 = gi.final_exclusive_partition(
        [("open", box(0, 0, 10, 10)),
         ("veg_walk", box(0, 0, 100, 0.03)),
         ("veg_slow", box(0, 0.03, 100, 0.06))], [],
        frame_poly=box(0, 0, 100, 10))
    m3 = st3["kind_claim_matrix"]["open"]
    print("hidden-split probe", m3)
    check("hidden split small claimants named",
          m3["hidden_cut_m2"] > 0.5
          and m3["hidden_by_claimant"].get("veg_walk", 0) > 0.01
          and m3["hidden_by_claimant"].get(
              "veg_slow", 0) > 0.01
          and sum(m3["hidden_by_claimant"].values())
          >= m3["hidden_cut_m2"] - 1.0, m3)
    # P0-2探针：诊断触发总量口径真值表
    check("diagnosis trigger pair over tol",
          gi.overlap_diagnosis_needed({"a∩b": 2.0}, 2.0, 1.0))
    check("diagnosis trigger total over tol, no pair",
          gi.overlap_diagnosis_needed({}, 6.9, 1.0))
    check("diagnosis trigger many small pairs total over",
          gi.overlap_diagnosis_needed({}, 0.4 * 20, 1.0))
    check("diagnosis not needed within tol",
          not gi.overlap_diagnosis_needed({}, 0.9, 1.0))
    print("PASS main checks")

# --- 五项清单3 合成探针（终局修复扩张/页脚）---
def _extra_checks():
    from shapely.geometry import Polygon
    # 自交 bowtie veg 面压 campus：修复扩张叶瓣不得
    # 留在 base 上（终局复切）
    bow = Polygon([(10,10),(90,90),(90,10),(10,90),(10,10)])
    areas=[("campus",box(0,0,100,100)),("veg_slow",bow)]
    a,c,st=gi.final_exclusive_partition(
        areas,[],frame_poly=box(0,0,100,100))
    check("invalid veg expansion recut vs campus",
          st["overlap_after_m2"]<=st["tolerance_m2"]
          and not st["pair_overlaps_m2"], st["pair_overlaps_m2"])
    # 多面小残余跨层重叠累积
    areas=[("open",box(0,0,200,100))]+[
        ("veg_walk",box(i*10,0,i*10+5,20)) for i in range(20)]
    a,c,st=gi.final_exclusive_partition(
        areas,[],frame_poly=box(0,0,200,100))
    check("many small cross-layer overlaps cleared",
          st["overlap_after_m2"]<=st["tolerance_m2"], st)
    # 页脚：窄图多长行 pitch>=1.2字高、字号>=4
    import orienteering_map as om
    lines=["Generator v6.70. "+"word "*40,
           "Unresolved areas: 100 faces / 1000 m2 pending.",
           "Vegetation grading fallback note. "+"text "*30,
           "Delivery gate: FAIL ("+"reason; "*20+")"]
    meas=lambda t,fs: len(t)*fs*0.18
    lay=om._footer_layout(lines,154,140,meas,bar_right_mm=86.5)
    bases=sorted(b for _t,_f,b in lay)
    pitches=[bases[i+1]-bases[i] for i in range(len(bases)-1)]
    check("footer fontsize floor 4pt",
          all(f>=4.0 for _t,f,_b in lay), lay)
    check("footer pitch >=1.2x font height",
          all(p>=1.2*4*0.3528-1e-9 for p in pitches),
          (pitches,lay))
    print("PASS five-items extra checks")

if __name__ == "__main__":
    # 入口在文件末尾明确调用两者（GPT第三轮P0-1）：
    # 旧结构 main() 在 _extra_checks 定义前执行、PASS
    # 先打印，_extra_checks 靠文件末无条件调用才运行
    # （import 时亦执行）。现统一入口，PASS 在全部
    # 检查之后打印。
    main()
    _extra_checks()
    print("PASS test_five_items_guard_conservation (all)")
