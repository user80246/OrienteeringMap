# -*- coding: utf-8 -*-
"""HRDEM 基线锁守关回归（v6.66 item9，2026-12-15 用户实跑报错）。

守的错误类：随包地区配置按图心自动套用 HRDEM 基线锁定，而基
线只登记了一张验收图（QE 1100×860）的 6 种采样规格；用户在
同一地区选新范围/新图心即「基线清单无此消费规格」生成失败。
通用规则：自动套用＝普通生成，未登记规格/同规格异图心用同一
份随包高程现算、公告并自动登记，永不停机；显式指定基线或
ORIMAP_HRDEM_STRICT=1＝验收复现，完整性失败硬停；登记规格且
哈希相符时两种模式都逐项核验（验收图原样复现）。

离线：只读随包基线 clip，无网络。用法（包根目录）：
    python regression/test_hrdem_baseline_lock.py
退出码 0 全过、1 有失败。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
for k in list(os.environ):
    if k.startswith("ORIMAP_HRDEM") or k in (
            "ORIMAP_OSM_SNAPSHOT", "ORIMAP_STAGE_H_SCOPE"):
        del os.environ[k]

import orienteering_map as om  # noqa: E402

FAILS = []
QE_LAT, QE_LON = 49.24211, -123.11240
MANIFEST = str(ROOT / "datasets/hrdem-baseline-qe/manifest.json")
TMP = tempfile.mkdtemp(prefix="hrdem-lock-test-")
CACHE = os.path.join(TMP, "auto.jsonl")


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def reset():
    for k in list(os.environ):
        if k.startswith("ORIMAP_HRDEM") or k in (
                "ORIMAP_OSM_SNAPSHOT", "ORIMAP_STAGE_H_SCOPE"):
            del os.environ[k]
    om._HRDEM_BL.update(manifest=None, roles={}, consumed={},
                        manifest_path=None, disabled=False, auto={})
    om._HRDEM_SUPP.update(loaded=False, info=None)
    om._HRDEM_NOCOVER_ANNOUNCED.clear()
    if os.path.exists(CACHE):
        os.remove(CACHE)
    os.environ["ORIMAP_HRDEM_AUTO_CACHE"] = CACHE


def run(fn):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            return fn(), buf.getvalue(), None
    except SystemExit as e:
        return None, buf.getvalue(), str(e)


def pinned_proj(lat=QE_LAT, lon=QE_LON):
    decl = om._hrdem_supplement_declination()[0]
    return om.Projector(lat, lon, decl_deg=decl)


# 1 用户路径（自动套用）新范围 792×770 → dtm 227×221 未登记：
#   现算成功＋人话公告＋缓存登记带日期
reset()
om._apply_bundled_region_defaults(QE_LAT, QE_LON)
check("auto marker set by region defaults",
      os.environ.get("ORIMAP_HRDEM_BASELINE_AUTO") == "1"
      and not om._hrdem_strict())
got, out, err = run(lambda: om.fetch_elevation_hrdem(
    pinned_proj(), 396.0, 385.0))
check("user path unregistered spec succeeds",
      err is None and got is not None and got[2].shape == (221, 227),
      f"err={err}")
check("announcement plain + says continue",
      "现算" in out and "继续生成" in out and "227x221" in out)
entries = [json.loads(x) for x in open(CACHE, encoding="utf-8")] \
    if os.path.exists(CACHE) else []
check("auto-registered in cache with date",
      len(entries) == 1 and entries[0]["key"].startswith("dtm|227x221|")
      and entries[0].get("date") and entries[0].get("grid_sha256"),
      str(entries))

# 2 用户路径同范围异图心（规格已登记、栅格哈希不同）：现算公告
reset()
om._apply_bundled_region_defaults(QE_LAT, QE_LON)
got, out, err = run(lambda: om.fetch_elevation_hrdem(
    pinned_proj(QE_LAT + 0.002, QE_LON + 0.002), 550.0, 430.0))
check("user path shifted centre succeeds",
      err is None and got is not None and got[2].shape == (204, 261),
      f"err={err}")
check("shifted centre announced as computed",
      "图心位置不同" in out and "继续生成" in out)

# 3 用户路径验收图原样（1100×860、登记规格）：核验通过、无现算公告
reset()
om._apply_bundled_region_defaults(QE_LAT, QE_LON)
got, out, err = run(lambda: om.fetch_elevation_hrdem(
    pinned_proj(), 550.0, 430.0))
check("user path exact baseline frame verifies",
      err is None and got is not None and got[2].shape == (204, 261)
      and "没有预先登记" not in out and not os.path.exists(CACHE),
      f"err={err}")

# 4 验收复现（显式指定基线）未登记规格：硬停＋人话说明
reset()
os.environ["ORIMAP_HRDEM_BASELINE"] = MANIFEST
got, out, err = run(lambda: om.fetch_elevation_hrdem(
    pinned_proj(), 396.0, 385.0))
check("explicit baseline unregistered spec hard-stops",
      err is not None and "验收复现已停止" in err
      and "227x221" in err, f"err={err}")

# 5 验收复现登记规格：通过（严格核验不误伤）
reset()
os.environ["ORIMAP_HRDEM_BASELINE"] = MANIFEST
got, out, err = run(lambda: om.fetch_elevation_hrdem(
    pinned_proj(), 550.0, 430.0))
check("explicit baseline registered spec passes",
      err is None and got is not None and got[2].shape == (204, 261),
      f"err={err}")

# 6 ORIMAP_HRDEM_STRICT=1 覆盖自动套用：未登记硬停
reset()
om._apply_bundled_region_defaults(QE_LAT, QE_LON)
os.environ["ORIMAP_HRDEM_STRICT"] = "1"
got, out, err = run(lambda: om.fetch_elevation_hrdem(
    pinned_proj(), 396.0, 385.0))
check("STRICT=1 overrides auto and hard-stops", err is not None)

# 7 普通生成基线清单缺失：公告停用、回退（不抛）；严格则硬停
reset()
os.environ["ORIMAP_HRDEM_BASELINE"] = os.path.join(TMP, "nope.json")
os.environ["ORIMAP_HRDEM_BASELINE_AUTO"] = "1"
got, out, err = run(om._hrdem_baseline_load)
check("auto missing manifest soft-disables",
      err is None and got is None and "继续生成" in out)
got, out, err = run(om._hrdem_supplement_declination)
check("auto missing manifest supplement soft",
      err is None and got is None)
reset()
os.environ["ORIMAP_HRDEM_BASELINE"] = os.path.join(TMP, "nope.json")
got, out, err = run(om._hrdem_baseline_load)
check("strict missing manifest hard-stops", err is not None)
got, out, err = run(om._hrdem_supplement_declination)
check("strict missing manifest supplement hard-stops",
      err is not None)

print(f"\n{'ALL PASS' if not FAILS else 'FAILURES: ' + str(FAILS)}")
sys.exit(1 if FAILS else 0)
