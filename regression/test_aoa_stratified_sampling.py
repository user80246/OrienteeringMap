# -*- coding: utf-8 -*-
"""AOA A+C 分层抽样回归（2026-12-24 Lijian 裁定）。

A 定义：参照域=全部露头冠层瓦片（frame 池，
200㎡/canopy>=0.2 工程过滤维持登记不变，过滤在调用方
lidar_lowband，本测试守选样层）。
C 实现：low_veg 五分位分层、层内 roughness 等距、
固定 240（每层 48）；池<=240 全取；层内不足时缺额按
层序轮转补足（_strata_quotas 冻结规则）。

守：
1. 池 N=239/240/241/479/480/679/720：样本量
   min(N,240)，样本 low 覆盖全程（min/max 与池一致），
   防整数 step 锯齿回归（479/480、719/720 覆盖不塌陷）；
2. 确定性：同输入两次结果逐个相同，输入顺序打乱
   （固定伪随机置换）结果集合相同；
3. 层内不足补足：_strata_quotas 不等层大小下缺额按
   层序轮转、总名额 240、不超各层容量；
4. stats 抽样账：grade_cells 产出方法标识/池量/
   样本 low 上下限/base/样本量；
5. 露头过滤不变：point_density<3 或 occlusion>0.75
   不入池（A 域定义边界）。

运行：python regression/test_aoa_stratified_sampling.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import literature_gate as lg


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra)
    assert cond, name


def make_pool(n):
    """low 单调铺满 0..0.72，roughness 与 low 弱相关
    且带确定性抖动，坐标互异。"""
    cells = []
    for i in range(n):
        low = 0.72 * i / max(1, n - 1)
        rough = 0.05 + 0.5 * ((i * 37) % 101) / 100.0
        cells.append({
            "id": f"c{i}",
            "point_density": 10.0,
            "occlusion_risk": 0.3,
            "low_veg_density_085_120": low,
            "roughness_m": rough,
            "slope_deg": 5.0,
            "canopy_occupancy": 0.8,
            "understory_occupancy": low,
            "ground_occupancy": 1 - low,
            "visibility": "unknown",
            "identity": "forest",
            "area_m2": 729.0,
            "_x": float(i % 40) * 27.0,
            "_y": float(i // 40) * 27.0,
        })
    return cells


# ---- 1. 池大小覆盖断言（防锯齿）----
for n in (239, 240, 241, 479, 480, 679, 720):
    pool = make_pool(n)
    sel, meta = lg._select_reference_cells(pool)
    lows = [c["low_veg_density_085_120"] for c in sel]
    check(f"N={n} 样本量", len(sel) == min(n, 240),
          f"got {len(sel)}")
    check(f"N={n} low覆盖全程",
          abs(min(lows) - 0.0) < 1e-12
          and abs(max(lows) - 0.72) < 1e-9,
          f"[{min(lows):.4f},{max(lows):.4f}]")
    check(f"N={n} meta账",
          meta["reference_exposed_pool"] == n
          and meta["reference_samples"] == len(sel)
          and abs(meta["reference_sample_low_max"]
                  - 0.72) < 1e-9
          and abs(meta["reference_pool_low_max"]
                  - 0.72) < 1e-9)
    if n > 240:
        check(f"N={n} 分层标识+每层48",
              meta["aoa_sampling_method"]
              == lg.AOA_SAMPLING_METHOD
              and meta["aoa_sampling_strata_quotas"]
              == [48] * 5
              and sum(meta["aoa_sampling_strata_sizes"])
              == n)
        # 每层实际取样数=48（按 low 分位归层复核）
        ordered = sorted(
            pool,
            key=lambda c: c["low_veg_density_085_120"])
        band_of = {}
        for s in range(5):
            for c in ordered[s * n // 5:(s + 1) * n // 5]:
                band_of[c["id"]] = s
        counts = [0] * 5
        for c in sel:
            counts[band_of[c["id"]]] += 1
        check(f"N={n} 每层实取48", counts == [48] * 5,
              str(counts))
    else:
        check(f"N={n} 全取标识",
              meta["aoa_sampling_method"]
              == lg.AOA_SAMPLING_METHOD_ALL)

# 锯齿对照：479 与 480 覆盖上限同为池上限（旧 step
# 在 479 只覆盖约半程）
for n in (479, 480, 719, 720):
    sel, _ = lg._select_reference_cells(make_pool(n))
    check(f"N={n} 无覆盖塌陷",
          max(c["low_veg_density_085_120"]
              for c in sel) > 0.71)

# ---- 2. 确定性 ----
pool = make_pool(679)
sel1, _ = lg._select_reference_cells(pool)
sel2, _ = lg._select_reference_cells(list(pool))
check("同输入两次逐个相同",
      [c["id"] for c in sel1] == [c["id"] for c in sel2])
perm = [pool[(i * 137) % 679] for i in range(679)]
assert len({c["id"] for c in perm}) == 679
sel3, _ = lg._select_reference_cells(perm)
check("输入置换结果集合相同",
      {c["id"] for c in sel1} == {c["id"] for c in sel3})

# ---- 3. 层内不足补足（冻结规则）----
q = lg._strata_quotas([10, 100, 100, 100, 100])
check("缺额层序轮转补足", q == [10, 58, 58, 57, 57],
      str(q))
q = lg._strata_quotas([0, 0, 300, 300, 300])
check("空层缺额补足", q == [0, 0, 80, 80, 80], str(q))
q = lg._strata_quotas([30, 40, 50, 60, 70])
check("缺额补足不超240", q == [30, 40, 50, 60, 60],
      str(q))
q = lg._strata_quotas([10, 20, 30, 40, 50])
check("全池<240名额=层大小", q == [10, 20, 30, 40, 50],
      str(q))
q = lg._strata_quotas([136, 136, 136, 136, 135])
check("常规五分位每层48", q == [48] * 5, str(q))
for sizes in ([10, 100, 100, 100, 100],
              [1, 2, 3, 400, 400],
              [47, 49, 100, 100, 100]):
    q = lg._strata_quotas(list(sizes))
    check(f"名额守恒 {sizes}",
          sum(q) == min(240, sum(sizes))
          and all(qi <= si for qi, si in zip(q, sizes)),
          str(q))

# 等距下标：含首尾、互异
idx = lg._equidistant_indices(136, 48)
check("等距下标含首尾互异",
      idx[0] == 0 and idx[-1] == 135
      and len(set(idx)) == 48)

# ---- 4. stats 抽样账（grade_cells 全链合成）----
cand = make_pool(20)
for i, c in enumerate(cand):
    c["id"] = f"cand{i}"
    c["area_m2"] = 500.0
ref = make_pool(679)
out, stats = lg.grade_cells(cand, reference_cells=ref,
                            reference_mode="frame")
check("grade_cells 状态OK",
      stats["aoa_reference_status"] == "OK")
check("stats 方法标识",
      stats["aoa_sampling_method"]
      == lg.AOA_SAMPLING_METHOD)
check("stats 池量/样本量",
      stats["reference_pool_cells"] == 679
      and stats["reference_exposed_pool"] == 679
      and stats["reference_samples"] == 240)
check("stats low覆盖",
      abs(stats["reference_sample_low_max"] - 0.72) < 1e-9
      and abs(stats["reference_pool_low_max"] - 0.72) < 1e-9
      and stats["reference_sample_low_min"] == 0.0)
check("stats base与factor分列",
      stats["aoa_threshold_base"] is not None
      and stats["aoa_threshold_factor"] == 1.6
      and abs(stats["aoa_threshold_base"] * 1.6
              - stats["aoa_threshold"]) < 1e-9,
      f"base={stats['aoa_threshold_base']}")

# ---- 5. 露头过滤不变 ----
pool = make_pool(300)
pool[0]["point_density"] = 2.9
pool[1]["occlusion_risk"] = 0.76
sel, meta = lg._select_reference_cells(pool)
check("露头过滤排除",
      meta["reference_exposed_pool"] == 298
      and all(c["id"] not in ("c0", "c1") for c in sel))

print("ALL PASS test_aoa_stratified_sampling")
