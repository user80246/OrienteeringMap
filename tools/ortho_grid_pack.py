# -*- coding: utf-8 -*-
"""为新区域预计算 1 m 正射身份格并登记清单（离线随包）。

用法（本地已有 CoV tif 时）:
  python tools/ortho_grid_pack.py <lat> <lon> <half_m>
在 datasets/cov-ortho-2022/grid-cache/ 生成 oi-*.npz 并更新
MANIFEST.json（SHA-256/范围/覆盖率/署名）。之后无 tif、
无网也能走随包格回退。格约 6 MB/帧，远小于 tif 677 MB。
"""
import hashlib, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

def main():
    lat, lon, half = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3])
    import orienteering_map as om
    import ortho_identity as oi
    proj = om.Projector(lat, lon)
    obj = oi.OrthoIdentity(proj, half, half, log=print)
    if not obj.ok:
        raise SystemExit("身份格构建失败：先放 tif 或联网")
    import glob
    import numpy as np
    d = oi._CACHE_DIR; grids = []
    for path in sorted(glob.glob(os.path.join(d, "*.npz"))):
        z = np.load(path)
        grids.append({"file": os.path.basename(path),
            "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
            "src": str(z["src"]), "crs": "EPSG:3157", "res_m": 1,
            "x0": float(z["x0"]), "y1": float(z["y1"]),
            "width": int(z["R"].shape[1]), "height": int(z["R"].shape[0]),
            "known_frac": round(float(((z["R"]|z["G"]|z["B"])>0).mean()), 4),
            "bytes": os.path.getsize(path)})
    json.dump({"dataset": "CoV 2022 orthophoto 1m identity grids (precomputed)",
        "attribution": "Contains information licensed under the Open Government Licence - City of Vancouver (orthophoto imagery 2022).",
        "note": "Offline fallback when geotiff tiles absent; loader verifies sha256 and frame coverage.",
        "grids": grids}, open(os.path.join(d, "MANIFEST.json"), "w"),
        indent=1, ensure_ascii=False)
    print(f"清单更新：{len(grids)} 格")

if __name__ == "__main__":
    main()
