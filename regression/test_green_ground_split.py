"""v6.69 回归（L10）：green_ground 拆面——只处理可见残留，主体保留，
小于最小色块省略，绝不产生 520 / 真绿。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shapely.geometry import box
import ground_identity as gi

FRAME = box(-1000, -1000, 1000, 1000)


def area(lst, kind):
    return sum(p.area for k, p in lst if k == kind)


def test():
    # 1) 大面 100x100，上层铺装盖住 99.9% 之外只留 0.5 m x 10 m 窄缝（5 m2 <16 m2）
    gg = box(0, 0, 100, 100)
    cover = box(0, 0, 100, 99.5)          # 留下 100x0.5 = 50 m2 窄带，宽 0.5 m < 1.6 m
    a, c, st = gi.green_ground_gate([("green_ground", gg), ("paved", cover)],
                                    [], [], FRAME)
    assert area(a, "veg_pending") == 0, "窄缝不得整面/成块转待勘"
    assert st["omitted_sliver_pieces"] == 1 and abs(st["omitted_sliver_m2"] - 50) < 1
    assert abs(area(a, "green_ground") - 100 * 99.5) < 1, "被盖主体保留"
    assert st["faces_converted"] == 0
    # 2) 残留是 20x20=400 m2 的宽块 → 只该块转待勘，主体保留
    cover2 = box(0, 0, 100, 100).difference(box(0, 0, 20, 20))
    a, c, st = gi.green_ground_gate([("green_ground", gg), ("paved", cover2)],
                                    [], [], FRAME)
    assert abs(area(a, "veg_pending") - 400) < 1
    assert abs(area(a, "green_ground") - (10000 - 400)) < 1
    assert st["faces_split"] == 1 and st["pending_pieces"] == 1
    assert abs(st["converted_in_frame_m2"] - 400) < 1, "账只计转待勘的残留，不计整面"
    # 3) 完全无覆盖的整面：整面转待勘（与 v6.68 同）
    a, c, st = gi.green_ground_gate([("green_ground", gg)], [], [], FRAME)
    assert abs(area(a, "veg_pending") - 10000) < 1 and area(a, "green_ground") < 1
    # 4) 完全被盖住：不动
    a, c, st = gi.green_ground_gate([("green_ground", box(0, 0, 10, 10)),
                                     ("paved", box(-5, -5, 20, 20))], [], [], FRAME)
    assert area(a, "veg_pending") == 0 and abs(area(a, "green_ground") - 100) < 1e-6
    # 5) 从不产生 520/真绿相关 kind
    kinds = {k for k, _ in a}
    assert not (kinds & {"garden", "flowerbed", "planting_bed", "veg_slow", "veg_walk", "veg_fight"})
    assert st["never_520"] and st["never_true_green"]
    # 6) 总面积守恒（无静默丢失）：转后 pending + green_ground + 省略 = 原面积
    a, c, st = gi.green_ground_gate([("green_ground", gg), ("paved", cover)], [], [], FRAME)
    tot = area(a, "veg_pending") + area(a, "green_ground") + st["omitted_sliver_m2"]
    assert abs(tot - 10000) < 1.0, tot
    # 7) 开关关闭 → 原样
    os.environ["ORIMAP_GG_PENDING"] = "0"
    a, c, st = gi.green_ground_gate([("green_ground", gg)], [], [], FRAME)
    del os.environ["ORIMAP_GG_PENDING"]
    assert area(a, "veg_pending") == 0
    print("PASS test_green_ground_split")


if __name__ == "__main__":
    test()
