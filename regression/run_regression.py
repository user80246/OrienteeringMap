# -*- coding: utf-8 -*-
"""v6.42 随版回归包：三项固定检查，离线可跑。

用法（在包根目录）：  python regression/run_regression.py
依赖：包内模块与 vegetation-db；解释器需装 requirements.txt。

检查项：
0. 床体派生格随包守卫（v6.58 甲1/甲3）——datasets/
   cov-ortho-2022/bed-cache/bed-windows.npz 须在包内、
   可加载、两窗口元数据与格形与 integration_r127 的
   BED_WINDOWS/0.5 m 格一致（v6.57 床体瓦片漏装缺陷的
   离线守卫；代际对象级对账在 verify_engine.py 35–38 项，
   需基线代产物，不在本离线包内跑）。
1. 植被知识库完整性——调 vegetation-db/verify_db.py，须全过。
2. 点云低带特征协议——QE 帧 400×400 m 窗口夹具（City 2022
   点云特征格裁切）上三格已知特征复现（与复跑 feats 表逐值
   对照，容差 2%），另在整窗上跑 410 候选检出，须出高置信
   候选（夹具内含杜鹃园密灌格，份额 0.19）。
3. .omap 地理参考自洽——合成 200 m 见方经 omap_export 于
   1:5000/10000/15000 导出，再按 OOM 标准正变换（原生坐标
   /1000、s = 格网因子 × 比例尺/1000）量回，跨度比须 ≈1。
   （守 2026-11-18 误报事故的病根：计分脚本旧换算 /100 且
   漏乘比例尺因子，合成误差恰 10000/scale。）
"""
import gzip
import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(PKG))

FAILS = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


# ---------------------------------------------------------------- 0
# v6.58 甲3：床体派生格（bed-cache）随包守卫（离线）。
try:
    import integration_r127 as _ir58
    _bc58 = _ir58.BED_CACHE_FILE
    _ok58 = _bc58.exists()
    _det58 = f"(path {_bc58})"
    if _ok58:
        _z58 = np.load(_bc58)
        _wins58 = np.asarray(_z58["windows"], dtype=float)
        _ok58 = len(_wins58) == len(_ir58.BED_WINDOWS) and all(
            np.allclose(w, bw)
            for w, bw in zip(_wins58, _ir58.BED_WINDOWS))
        for _i58, (_e0, _e1, _n0, _n1) in enumerate(
                _ir58.BED_WINDOWS):
            _gw58 = int(round((_e1 - _e0) / 0.5))
            _gh58 = int(round((_n1 - _n0) / 0.5))
            _ok58 = _ok58 and tuple(
                _z58[f"w{_i58}_m_exg"].shape) == (_gh58, _gw58) \
                and tuple(_z58[f"w{_i58}_std_g"].shape) == \
                (_gh58, _gw58)
        # 消费端实读一窗（与 bed_objects 同一入口）
        _ok58 = _ok58 and _ir58._bed_cache_window(
            *_ir58.BED_WINDOWS[0]) is not None
        _det58 = f"(windows {len(_wins58)}, size {_bc58.stat().st_size} B)"
    check("bed-cache shipped & readable", _ok58, _det58)
except Exception as _e58:
    check("bed-cache shipped & readable", False, f"({_e58})")

# ---------------------------------------------------------------- 1
r = subprocess.run([sys.executable, str(PKG / "vegetation-db"
                                        / "verify_db.py")],
                   capture_output=True, text=True,
                   cwd=str(PKG / "vegetation-db"))
check("vegetation-db verify", "All checks passed." in r.stdout,
      f"(rules 等计数见 verify 输出) rc={r.returncode}")

# ---------------------------------------------------------------- 2
import numpy as np
from shapely.geometry import box
import lidar_lowband as lb
from orienteering_map import Projector

FIX = HERE / "fixtures" / "qe_window.npz"
meta = json.loads(Path(str(FIX) + ".json").read_text(encoding="utf-8"))
proj = Projector(meta["frame_lat0"], meta["frame_lon0"], decl_deg=0.0)
import os
os.environ["ORIMAP_LIDAR_NPZ"] = str(FIX)
grid, err = lb.load_grid(proj, 200, 200)
check("lowband fixture loads", grid is not None, f"({err or ''})")
if grid is not None:
    # (cen_e, cen_n) 为 QE 帧口径；夹具本地 = (+220, -180)
    samples = [
        (-189.5, 67.5, 2.8272, 0.0066, 29.5062, 0.2099),
        (125.5, -85.5, 10.4691, 0.1886, 15.9630, 0.7531),
        (-90.5, -49.5, 7.2222, 0.0491, 10.4074, 0.9383),
    ]
    worst = 0.0
    for ce, cn, d_ref, s_ref, g_ref, o_ref in samples:
        f = grid.unit_feats(box(ce - 4.5, cn - 4.5, ce + 4.5, cn + 4.5))
        for mine, ref in [(f["lb_dens"], d_ref),
                          (f["lb_share_c3"], s_ref),
                          (f["gnd_dens"], g_ref),
                          (f["lb_occ1"], o_ref)]:
            worst = max(worst, abs(mine - ref) / max(1e-9, abs(ref)))
    check("lowband features reproduce", worst < 0.02,
          f"(worst rel diff {worst:.4f})")
    share9, has_c3, k, (e0, n1) = grid.share_grid9()
    whole = box(-200, -200, 200, 200)
    cands = lb._find_candidates(grid, whole, share9, has_c3, e0, n1, k)
    check("410 candidates fire on fixture",
          any(c["high_conf"] for c in cands),
          f"({len(cands)} candidates, "
          f"{sum(c['high_conf'] for c in cands)} high-conf)")

# ---------------------------------------------------------------- 3
import omap_export

NS = "{http://openorienteering.org/apps/mapper/xml/v2}"


def _span_ratio(omap_path, expect_m=200.0):
    raw = open(omap_path, "rb").read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    root = ET.fromstring(raw)
    geo = root.find(f"{NS}georeferencing")
    scale = int(geo.get("scale"))
    gsf = float(geo.get("grid_scale_factor", "1"))
    griv = float(geo.get("grivation", "0"))
    s = gsf * scale / 1000.0
    pts = []
    objects = root.find(f".//{NS}objects")
    for obj in objects.iter(f"{NS}object"):
        for coords in obj.iter(f"{NS}coords"):
            for tok in (coords.text or "").split(";"):
                parts = tok.split()
                if len(parts) >= 2:
                    pts.append((float(parts[0]), float(parts[1])))
    if len(pts) < 2:
        return None
    xs = [p[0] / 1000.0 * s for p in pts]
    ys = [-p[1] / 1000.0 * s for p in pts]
    g = math.radians(griv)
    dx = [x * math.cos(g) - y * math.sin(g) for x, y in zip(xs, ys)]
    span = max(dx) - min(dx)
    return span / expect_m


for sc in (5000, 10000, 15000):
    proj2 = Projector(49.2417, -123.1120, decl_deg=0.0)
    sq = box(-100, -100, 100, 100)
    ctx = {"title": "regression", "proj": proj2, "lat": 49.2417,
           "lon": -123.1120, "scale": sc, "style": "forest",
           "interval": 5, "decl_deg": 0.0, "half_w": 300,
           "half_h": 300, "areas": [("forest", sq)], "canopy": [],
           "oob": [], "buildings": [], "roads": [],
           "road_levels": {}, "waters_line": [], "barriers": [],
           "railways": [], "powerlines": [], "aerialways": [],
           "cliffs": [], "points": [], "peaks": [],
           "contour_pack": None, "elev": None}
    import numpy as _np
    _xs = _np.linspace(-300, 300, 13)
    _ys = _np.linspace(-300, 300, 13)
    ctx["elev"] = (_xs, _ys, _np.zeros((13, 13)))
    out = HERE / f"_tmp_square_{sc}.omap"
    try:
        omap_export.export_omap(str(out), ctx)
        ratio = _span_ratio(out)
        check(f"omap span @1:{sc}", ratio is not None
              and abs(ratio - 1.0) < 0.01, f"(ratio {ratio})")
    except Exception as e:
        check(f"omap span @1:{sc}", False, f"({e})")
    finally:
        out.unlink(missing_ok=True)

print()
if FAILS:
    print(f"{len(FAILS)} CHECK(S) FAILED: {FAILS}")
    sys.exit(1)
print("All regression checks passed.")
