"""Olive 520 management identity outranks vegetation grades.

Lijian 2026-12-21: QE quarry garden is forbidden, colour wrong.
Root cause: final partition subpriority put graded vegetation
(80-90) above garden/flowerbed olive (56), so canopy/low-band
grading cut the forbidden display garden into 406/408/410.
Identity before grade: olive wins; water/road/building (higher
layers) still cut ponds and paths out of the garden.

Run: python regression/test_garden_520_priority.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shapely.geometry import box
import ground_identity as gi


def _area(faces, kind):
    return sum(p.area for k, p in faces if k == kind)


def test_garden_not_cut_by_grades():
    frame = box(0, 0, 100, 100)
    areas = [("park", box(0, 0, 100, 100)),
             ("garden", box(10, 10, 90, 90))]
    canopy = [("veg_fight", box(20, 20, 80, 80)),   # 410
              ("veg_slow", box(0, 0, 100, 60)),     # 406
              ("forest", box(0, 40, 100, 100))]     # 405
    a, c, st = gi.final_exclusive_partition(areas, canopy, [], frame)
    assert st["ok"] and st["assert_ok"], st
    # whole garden survives as olive 520
    assert abs(_area(a + c, "garden") - 6400) < 1.0, _area(a + c, "garden")
    # no graded face remains inside the garden
    garden = box(10, 10, 90, 90)
    for k, p in a + c:
        if k in ("veg_fight", "veg_slow", "forest"):
            assert p.intersection(garden).area < 1.0, (k, p.area)


def test_garden_beats_paved_platform_water_beats_garden():
    # QE Large Quarry Garden: one 25k m2 paved platform face
    # covered 83% of the garden; olive must claim before road,
    # but the pond inside stays water.
    frame = box(0, 0, 100, 100)
    areas = [("paved", box(0, 0, 100, 100)),
             ("garden", box(10, 10, 90, 90)),
             ("water", box(60, 60, 90, 90))]
    a, c, st = gi.final_exclusive_partition(areas, [], [], frame)
    assert st["ok"] and st["assert_ok"], st
    assert abs(_area(a + c, "garden") - (6400 - 900)) < 1.0
    assert abs(_area(a + c, "water") - 900) < 1.0
    assert abs(_area(a + c, "paved") - (10000 - 6400)) < 1.0


def test_road_and_water_still_cut_garden():
    frame = box(0, 0, 100, 100)
    areas = [("garden", box(10, 10, 90, 90)),
             ("water", box(60, 60, 90, 90)),
             ("paved", box(45, 0, 55, 100))]
    a, c, st = gi.final_exclusive_partition(areas, [], [], frame)
    assert st["ok"] and st["assert_ok"], st
    # garden minus pond only: path corridors are cut out of
    # garden faces by _garden_path_cut before the partition,
    # so a paved face here is platform, not a path
    expect = 6400 - 900
    assert abs(_area(a + c, "garden") - expect) < 1.0, _area(a + c, "garden")


if __name__ == "__main__":
    test_garden_not_cut_by_grades()
    test_garden_beats_paved_platform_water_beats_garden()
    test_road_and_water_still_cut_garden()
    print("garden 520 priority tests PASS")
