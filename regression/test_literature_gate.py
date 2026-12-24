# -*- coding: utf-8 -*-
"""文献引擎判级门单测（合成 cell，不依赖真实点云）。

守四条：连续速度比落档、visibility unknown 保守变体
（406/408 不伪造 407/409）、reject 分层记账不消失、
封顶 408。运行：python regression/test_literature_gate.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import literature_gate as lg


def cell(i, low, rough=0.1, slope=5.0, canopy=0.8, pdens=20.0,
         occ=0.1, area=729.0):
    return {"id": str(i), "area_m2": area,
            "canopy_occupancy": canopy,
            "understory_occupancy": low,
            "ground_occupancy": 1 - low,
            "low_veg_density_085_120": low,
            "slope_deg": slope, "roughness_m": rough,
            "point_density": pdens, "occlusion_risk": occ,
            "visibility": "unknown", "identity": "forest",
            "_x": i * 30.0, "_y": 0.0, "_coverage": 1.0,
            "_cells": 729}


def main():
    cells = [cell(i, low) for i, low in
             enumerate([0.02, 0.5, 0.7])]
    cells.append(cell(99, 0.5, canopy=0.0))       # 无冠绿门
    cells.append(cell(100, 0.99, rough=1.0, slope=60.0))  # 极慢
    out, stats = lg.grade_cells(cells, reference_mode="legacy")  # 合成单测明确旧参照口径; frame缺参照须invalid见test_aoa_reference_and_410_guard
    assert out[0]["symbol"] == "405" and out[0]["kind"] == "forest_provisional", out[0]  # 速度405不进已确认白
    # visibility unknown -> poor 变体 406/408，绝不 407/409
    assert out[1]["symbol"] == "406", out[1]
    assert out[2]["symbol"] == "408", out[2]
    assert all(o["symbol"] not in ("407", "409") for o in out)
    assert all(o["visibility_assumed"] for o in out[:3])
    # reject/超域退浅蓝待勘，不按速度落级
    assert out[3]["layer"] == "reject_pending" and out[3]["kind"] == "veg_pending", out[3]
    assert stats["pending_reject_m2"] == 729.0
    assert "NO_CANOPY_GREEN_GATE" in out[3]["reject_reasons"]
    assert stats["reject_reason_m2"].get(
        "NO_CANOPY_GREEN_GATE") == 729.0
    # 封顶 408：极慢 cell 速度档 410 降 408 并记账
    assert out[4]["symbol"] == "410" and out[4]["kind"] == "veg_walk", out[4]
    assert out[4]["capped_410"] and \
        stats["capped_410_to_408_m2"] == 729.0
    # 速度比单调：密度越高越慢
    speeds = [o["speed_ratio"] for o in out[:3]]
    assert speeds == sorted(speeds, reverse=True), speeds
    # 系数冻结显式
    assert lg.GATE_CONFIG["density_penalty"] == 0.60
    assert lg.GATE_CONFIG["thresholds"] == (0.20, 0.60, 0.70)
    print("test_literature_gate PASS", stats["layer_m2"],
          stats["symbol_m2"])


if __name__ == "__main__":
    main()
