"""侧车完整性守卫（2026-12-21 餐厅门口植被被忽略）。

病灶：支线副本打包剥掉 datasets/ 整套裁定侧车，
ruling-faces 落图 0 面（U01 410 带＋餐厅门前 520 全丢），
交付门仍 PASS_WITH_WARNING——缺失只打印不入账。
守卫：(1) 随包侧车目录必须在场；(2) 缺失登记入交付门 FAIL。
他处出图无文件命中属正常，目录不存在＝包不完整。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ground_identity as gi

EXPECTED_DIRS = [
    "bank-rulings", "building-verdicts", "builtfix-rulings",
    "detailaudit-holes", "detailaudit-seams", "face-verdicts",
    "identity-renames", "line-suppressions", "lot-bays",
    "lot-steps", "osm-area-suppressions", "paved-supplements",
    "pending-open", "plan-suppressions", "platform-edges",
    "platform-outlines", "roof-verdicts", "ruling-faces",
    "shore-bank-candidates", "stairways", "veg-overprint-cuts",
]


def main():
    base = os.path.join(os.path.dirname(__file__), "..", "datasets")
    missing = [d for d in EXPECTED_DIRS
               if not os.path.isdir(os.path.join(base, d))
               or not any(os.path.isfile(os.path.join(base, d, f))
                          for f in os.listdir(os.path.join(base, d)))]
    assert not missing, f"sidecar dirs missing/empty in package: {missing}"

    # QE 裁定面文件在场且含 U01 带与餐厅门前 520 集
    import json
    doc = json.load(open(os.path.join(
        base, "ruling-faces", "queen-elizabeth-park.json")))
    sets = doc["sets"]
    assert sets["u01_belt410"]["polygons"], "U01 belt empty"
    assert sets["platform_olive520"]["polygons"], "platform olive empty"

    # 缺失登记必须让交付门 FAIL（不得静默 PASS）
    ok_metrics = {"unidentified_share": 0.0, "unresolved_share": 0.0,
                  "pending_share": 0.0}
    assert gi.delivery_gate(dict(ok_metrics))["pass"]
    bad = dict(ok_metrics, missing_sidecar_dirs=["ruling-faces"])
    gate = gi.delivery_gate(bad)
    assert not gate["pass"] and gate["status"] == "FAIL", gate
    assert any("ruling-faces" in f for f in gate["failures"]), gate
    print("test_sidecar_completeness PASS")


if __name__ == "__main__":
    main()
