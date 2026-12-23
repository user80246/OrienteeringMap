"""2026-12-22 裁定回归：CHM 密闭冠层不豁免，仍转 provisional 待勘。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shapely.geometry import box
import ground_identity as gi

def test():
    forest = box(0, 0, 100, 100)
    areas = [("forest", forest)]
    # 无佐证：转待勘（v6.68 行为不变）
    a, c, st = gi.provisional405_to_pending(areas, [])
    assert a[0][0] == "veg_pending" and st["faces"] == 1
    # CHM 过半重叠：不豁免，仍转待勘，chm 计数记候选
    a, c, st = gi.provisional405_to_pending(areas, [], chm_polys=[box(0, 0, 100, 60)])
    assert a[0][0] == "veg_pending" and st["chm_kept_faces"] == 1 and st["faces"] == 1
    # CHM 不足半：仍转待勘
    a, c, st = gi.provisional405_to_pending(areas, [], chm_polys=[box(0, 0, 100, 30)])
    assert a[0][0] == "veg_pending"
    print("PASS test_chm_corroboration")

if __name__ == "__main__":
    test()
