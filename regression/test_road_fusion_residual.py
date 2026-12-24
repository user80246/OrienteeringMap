"""Road-platform fusion residual (2026-12-20 QE).

QE residual was not ink: fusion audit read deep/junction/seam/
mouth all 0, but the delivery gate never ran -- a face with a
hole outside its shell ("unable to assign free hole to a shell")
threw TopologyException in direct unary_union/difference calls
(clip rescue + final exclusive partition), so both stages were
skipped wholesale.  Generic rule: every face entering fusion /
partition / rescue is repaired (make_valid) first, and line
clipping against a paved plane never falls back to returning
the unclipped line (closed mouth inside the platform).

Run: python regression/test_road_fusion_residual.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shapely.geometry import Polygon, box
import ground_identity as gi
import paved_fusion as pf


def free_hole_face():
    # shell 0..10, hole ring entirely outside the shell: invalid,
    # direct unary_union/difference raises TopologyException
    return Polygon([(0, 0), (10, 0), (10, 10), (0, 10)],
                   holes=[[(20, 20), (22, 20), (22, 22), (20, 22)]])


def test_partition_survives_free_hole_face():
    frame = box(-5, -5, 40, 40)
    areas = [("park", box(-5, -5, 40, 40)),
             ("paved", box(0, 0, 30, 8)),          # platform
             ("veg_walk", free_hole_face())]        # 408, invalid
    canopy = [("forest", box(0, 0, 30, 30))]
    a, c, st = gi.final_exclusive_partition(
        areas, canopy, [box(25, 25, 35, 35)], frame)
    assert st["ok"] and st["assert_ok"], st
    assert st["failed_faces"] == 0, st
    assert abs(st["overlap_after_m2"]) <= st["tolerance_m2"], st
    # road/platform layer must not be covered by vegetation
    assert not st["pair_overlaps_m2"], st


def test_robust_union_repairs_free_hole():
    u = gi.robust_union([free_hole_face(), box(5, 5, 15, 15)])
    assert u is not None and u.is_valid and u.area > 100


def test_line_clip_against_invalid_plane_no_closed_mouth():
    plane = free_hole_face()  # invalid paved plane 0..10
    segs = pf.split_coords_outside([(-5, 5), (15, 5)], plane)
    # no returned segment may end deep inside the plane
    deep = box(0, 0, 10, 10).buffer(-pf.DEEP_M)
    from shapely.geometry import Point
    for cs in segs:
        for pt in (cs[0], cs[-1]):
            assert not deep.covers(Point(pt)), (cs, segs)
    # outside parts survive (mouth opens at platform edge)
    total = sum(abs(cs[-1][0] - cs[0][0]) for cs in segs)
    assert total >= 9.0, segs


def test_visible_paved_with_invalid_cover():
    areas = [("paved", box(0, 0, 30, 30)),
             ("veg_walk", free_hole_face())]
    vis = pf.visible_paved(areas)
    assert vis["plane_vis"] is not None
    assert vis["plane_vis"].is_valid
    assert vis["stats"]["visible_area_m2"] < 900


def test_partition_never_returns_none_geom():
    from shapely.geometry import Polygon as _P
    areas = [("park", box(0, 0, 10, 10)), ("veg_walk", _P()),
             ("forest", None)]
    a, c, st = gi.final_exclusive_partition(
        areas, [("forest", _P())], [], box(0, 0, 10, 10))
    assert all(p is not None for _k, p in a + c), (a, c)


if __name__ == "__main__":
    test_partition_survives_free_hole_face()
    test_robust_union_repairs_free_hole()
    test_line_clip_against_invalid_plane_no_closed_mouth()
    test_visible_paved_with_invalid_cover()
    test_partition_never_returns_none_geom()
    print("road fusion residual tests PASS")
