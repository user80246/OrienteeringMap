"""Backend half of the save/open-file round-trip proof.

Feeds a payload with exactly the field set lib/fileIo.ts exports
through the real pydantic models the import endpoints use —
MapCreate (POST /maps), MapUpdate (PUT /maps/{id}), BaseImageIn
(PUT /maps/{id}/base-image) — and asserts nothing is lost, focusing
on the fields the task names: whiteout_strokes, the layout's three
drag positions (title_pos / desc_pos / org_pos) and base_transform.
Also asserts bad content is rejected by the models (the editor's
import rolls the half-created map back in that case).

Run: ~/workspace/tools/orimap-local-venv/bin/python frontend/scripts/prove-file-io.py
"""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from pydantic import ValidationError  # noqa: E402

from models.maps import BaseImageIn, MapCreate, MapOut, MapUpdate, new_id, utcnow  # noqa: E402

PAYLOAD = {
    "name": "文件往返示例图",
    "description": "备注一行",
    "scale": 5000,
    "width": 1050,
    "height": 1485,
    "contour_interval": 5,
    "declination": 15.2,
    "base_image": "data:image/png;base64,iVBORw0KGgo=",
    "base_opacity": 0.45,
    "base_visible": False,
    "base_transform": {"dx": 12.5, "dy": -30, "scale": 1.4},
    "layout": {
        "event_name": "城市定向挑战赛",
        "organizer": "市定向运动协会",
        "show_desc": True,
        "sponsors": [
            {"id": "sp1", "name": "山地户外", "logo": None, "x": 0.13, "y": 0.955, "scale": 1.4, "aspect": 2}
        ],
        "event_info": {
            "show": True,
            "meeting_point": "Main Mall 南端广场",
            "start_interval": "1 分钟",
            "closing_time": "60 分钟",
            "safety": "注意行人",
        },
        "title_pos": {"x": 0.42, "y": 0.05},
        "desc_pos": {"x": 0.78, "y": 0.07},
        "org_pos": {"x": 0.16, "y": 0.86},
    },
    "whiteout_strokes": [
        {"points": [[700, 30], [900, 44], [1012, 120]], "radius": 55},
        {"points": [[26, 1452], [380, 1450]], "radius": 62},
    ],
    "features": [
        {"id": "f1", "symbol": "lake", "points": [[100, 100], [300, 100], [300, 260], [100, 260]], "text": None, "surveyed": True},
        {"id": "f2", "symbol": "boulder", "points": [[500, 500]], "text": None},
    ],
    "controls": [
        {"id": "c0", "kind": "start", "x": 520, "y": 1300},
        {"id": "c1", "kind": "control", "x": 880, "y": 880, "code": 33, "d": "壕沟", "d_sym": "2.10", "f": "1.5m", "g": "东侧"},
        {"id": "c2", "kind": "finish", "x": 700, "y": 1300},
    ],
}

CREATE_KEYS = ("name", "description", "scale", "width", "height", "contour_interval", "declination", "base_transform", "layout", "whiteout_strokes")


def norm(v):
    """pydantic dumps points as tuples; the file format uses lists."""
    if isinstance(v, tuple):
        return [norm(x) for x in v]
    if isinstance(v, list):
        return [norm(x) for x in v]
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items()}
    return v
UPDATE_KEYS = ("name", "description", "scale", "width", "height", "contour_interval", "declination", "base_opacity", "base_visible", "base_transform", "layout", "whiteout_strokes", "features", "controls")


def main() -> None:
    # 1. Create step: the layout/whiteout/base-transform blocks survive.
    create = MapCreate(**{k: PAYLOAD[k] for k in CREATE_KEYS})
    dumped = create.model_dump()
    for k in CREATE_KEYS:
        assert norm(dumped[k]) == norm(PAYLOAD[k]), f"create round trip lost {k}: {dumped[k]!r} != {PAYLOAD[k]!r}"
    assert create.layout.title_pos.x == 0.42 and create.layout.desc_pos.y == 0.07 and create.layout.org_pos.x == 0.16
    assert create.whiteout_strokes[0].radius == 55 and create.whiteout_strokes[1].points[1] == (380, 1450)
    assert create.base_transform.dx == 12.5 and create.base_transform.scale == 1.4

    # 2. Update step: features/controls (incl. the Phase G symbol ids) survive.
    update = MapUpdate(**{k: PAYLOAD[k] for k in UPDATE_KEYS})
    dumped = update.model_dump()
    for k in UPDATE_KEYS:
        if k in ("features", "controls"):
            # Sparse file items gain model defaults (c..h "", *_sym
            # None) — lossless means: every field the file carries
            # comes back unchanged, nothing present is dropped.
            for src_item, out_item in zip(PAYLOAD[k], dumped[k]):
                for field, value in src_item.items():
                    assert norm(out_item[field]) == norm(value), f"update round trip lost {k}.{field}"
            assert len(dumped[k]) == len(PAYLOAD[k])
        else:
            assert norm(dumped[k]) == norm(PAYLOAD[k]), f"update round trip lost {k}"
    assert update.controls[1].d_sym == "2.10" and update.controls[1].code == 33
    # Phase K1: the field-check flag round-trips; a feature saved
    # before it existed (f2 has no key) loads as unchecked, not lost.
    assert update.features[0].surveyed is True and update.features[1].surveyed is False

    # 3. Base-image step accepts the data URL.
    assert BaseImageIn(base_image=PAYLOAD["base_image"]).base_image == PAYLOAD["base_image"]

    # 4. A stored document built the way the router builds it
    #    (_new_doc + the update's $set) reads back through MapOut whole.
    now = utcnow()
    doc = {
        "id": new_id(),
        "owner_id": "u1",
        **create.model_dump(),
        "base_image": PAYLOAD["base_image"],
        "has_base_image": True,
        "base_opacity": PAYLOAD["base_opacity"],
        "base_visible": PAYLOAD["base_visible"],
        "features": update.model_dump()["features"],
        "controls": update.model_dump()["controls"],
        "created_at": now,
        "updated_at": now,
    }
    out = MapOut(**doc)
    assert out.layout.org_pos.x == 0.16 and out.whiteout_strokes[0].radius == 55
    assert out.base_transform.dy == -30 and out.controls[1].d_sym == "2.10"

    # 4b. Phase K0 regression: paper size survives a full save + reload.
    # The map was created A4 landscape; the user switches the paper to
    # A4 portrait in 图面设定 and saves (PUT) — after a reload the new
    # size must still be there. Before K0, MapUpdate had no width /
    # height at all, so the PUT silently dropped the change.
    assert (out.width, out.height) == (1050, 1485)
    resized = MapUpdate(**{**{k: PAYLOAD[k] for k in UPDATE_KEYS}, "width": 1485, "height": 1050})
    doc2 = {**doc, **resized.model_dump(), "updated_at": now}
    out2 = MapOut(**doc2)
    assert (out2.width, out2.height) == (1485, 1050), f"paper size reverted after save: {out2.width}x{out2.height}"

    # 5b. Phase K3: declination + version snapshots round-trip through
    # the update -> stored doc -> MapOut path.
    snapshot = {
        "name": PAYLOAD["name"],
        "description": "",
        "scale": 5000,
        "width": 1050,
        "height": 1485,
        "contour_interval": 5,
        "declination": 15.2,
        "base_transform": {"dx": 0, "dy": 0, "scale": 1},
        "layout": PAYLOAD["layout"],
        "whiteout_strokes": PAYLOAD["whiteout_strokes"],
        "features": PAYLOAD["features"],
        "controls": PAYLOAD["controls"],
    }
    versioned = MapUpdate(
        **{
            **{k: PAYLOAD[k] for k in UPDATE_KEYS},
            "versions": [{"id": "v1", "created_at": "2026-11-10T01:00:00Z", "label": "实勘前", "snapshot": snapshot}],
        }
    )
    doc3 = {**doc, **versioned.model_dump(), "updated_at": now}
    out3 = MapOut(**doc3)
    assert out3.declination == 15.2
    assert len(out3.versions) == 1 and out3.versions[0].label == "实勘前"
    assert out3.versions[0].snapshot.features[0].surveyed is True
    assert out3.versions[0].snapshot.controls[1].d_sym == "2.10"
    # A document stored before K3 (no declination / versions keys at
    # all) still reads back, with the new fields defaulted.
    legacy = {k: v for k, v in doc.items() if k not in ("declination", "versions")}
    out_legacy = MapOut(**legacy)
    assert out_legacy.declination is None and out_legacy.versions == []

    # 5. Bad content is rejected by the models (import then rolls back).
    bad_cases = [
        ("whiteout radius 0", lambda: MapCreate(name="x", whiteout_strokes=[{"points": [[0, 0]], "radius": 0}])),
        ("layout pos out of range", lambda: MapCreate(name="x", layout={"desc_pos": {"x": 1.5, "y": 0.5}})),
        ("bogus control kind", lambda: MapUpdate(**{**{k: PAYLOAD[k] for k in UPDATE_KEYS}, "controls": [{"id": "c", "kind": "bogus", "x": 0, "y": 0}]})),
        ("scale too small", lambda: MapCreate(name="x", scale=100)),
        ("empty name", lambda: MapCreate(name="")),
        ("declination out of range", lambda: MapCreate(name="x", declination=999)),
        ("version without snapshot", lambda: MapUpdate(**{**{k: PAYLOAD[k] for k in UPDATE_KEYS}, "versions": [{"id": "v", "created_at": "2026-11-10T00:00:00Z"}]})),
        ("too many versions", lambda: MapUpdate(**{**{k: PAYLOAD[k] for k in UPDATE_KEYS}, "versions": [{"id": f"v{i}", "created_at": "2026-11-10T00:00:00Z", "snapshot": snapshot} for i in range(21)]})),
    ]
    for label, fn in bad_cases:
        try:
            fn()
        except ValidationError:
            continue
        raise AssertionError(f"bad case not rejected: {label}")

    print("prove-file-io.py: backend model round trip OK (create/update/base-image/MapOut + K3 versions/declination + 8 rejections)")


if __name__ == "__main__":
    main()
