"""回归：provisional_405 候选进文献门改标（2026-12-21 浅蓝瓶颈）。

病灶：判级链互斥划分的 forest 面与 veg_* 面不重叠，
provisional「林地身份过半重叠」测试结构性失败，而文献门
只收 forest_unknown/green_ground，候选从不进门、直转浅蓝。
修复：门前同口径改标 forest_unknown；残余照旧浅蓝，
provisional405→浅蓝裁定不变。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shapely.geometry import box
import ground_identity as gi


def test():
    # 互斥划分形态：forest 与 veg_slow 相邻不重叠（链产面）
    areas = [("forest", box(0, 0, 100, 100)),
             ("veg_slow", box(100, 0, 200, 100))]
    a, st = gi.relabel_provisional405_for_gate(areas, [])
    assert a[0][0] == "forest_unknown" and st["faces"] == 1, (a, st)
    assert a[1][0] == "veg_slow"
    # 残余路径不变：改标面未经文献门落级 → NC-1 浅蓝待勘
    a2, _c, st2 = gi.unknown_ground_pending(a, [])
    assert a2[0][0] == "veg_pending" and st2["faces"] == 1, (a2, st2)

    # 已确认 405：forest 被 veg_slow 过半重叠（分层形态）不改标
    areas = [("forest", box(0, 0, 100, 100)),
             ("veg_slow", box(0, 0, 100, 60))]
    a, st = gi.relabel_provisional405_for_gate(areas, [])
    assert a[0][0] == "forest" and st["faces"] == 0, (a, st)

    # CHM 不豁免（2026-12-22 裁定）：改标进文献门判级
    areas = [("forest", box(0, 0, 100, 100))]
    a, st = gi.relabel_provisional405_for_gate(
        areas, [], chm_polys=[box(0, 0, 100, 60)])
    assert a[0][0] == "forest_unknown" and st["chm_kept_faces"] == 1 and st["faces"] == 1, (a, st)

    # canopy 候选不改标（文献门只消费 areas），门后照旧转待勘
    canopy = [("forest", box(0, 0, 100, 100))]
    a, st = gi.relabel_provisional405_for_gate([], canopy)
    assert st["faces"] == 0
    _a, c, st = gi.provisional405_to_pending([], canopy)
    assert c[0][0] == "veg_pending" and st["faces"] == 1, (c, st)

    # 改标与转待勘同口径：同一候选集
    areas = [("forest", box(0, 0, 100, 100)),
             ("forest", box(200, 0, 300, 100)),
             ("veg_walk", box(200, 0, 300, 80))]
    a, st_r = gi.relabel_provisional405_for_gate(areas, [])
    a3, _c, st_p = gi.provisional405_to_pending(areas, [])
    assert st_r["faces"] == st_p["faces"] == 1, (st_r, st_p)
    assert a[0][0] == "forest_unknown" and a3[0][0] == "veg_pending"
    assert a[1][0] == a3[1][0] == "forest"

    # 开关关闭：不改标（回 v6.66 口径）
    os.environ["ORIMAP_PROV405_PENDING"] = "0"
    try:
        a, st = gi.relabel_provisional405_for_gate(
            [("forest", box(0, 0, 100, 100))], [])
        assert a[0][0] == "forest" and st["faces"] == 0
    finally:
        del os.environ["ORIMAP_PROV405_PENDING"]
    print("PASS test_prov405_gate_relabel")


if __name__ == "__main__":
    test()
