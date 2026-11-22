"""温哥华市开放数据接入（修复批 4，2026-11-19）。

Lijian 定调：不能单靠 OSM 制图。市开放数据目录 API
（opendata.vancouver.ca，Opendatasoft）从引擎侧可直
连（瓦片主机才挡）。第一条接线＝公共树清单（Public
trees，18.4 万条，含公园树与行道树，带坐标/树种/树
高/胸径，工作日更新）：作散树点主源，冠层极大值降
为补充（清单覆盖外/无清单城市自动回退）。

口径：
- 只收真树：genus=PLANTING 是空植位、剔除；无坐标
  剔除。
- 按帧心半径一次拉全（分页 100/页），落盘缓存
  .cov-cache/（键＝帧心 0.01°＋半径百米），重复渲染
  不重复打 API；缓存只存经纬度原值，坐标变换每次现
  算（磁偏/投影随帧）。
- 任何失败（离线/超时/非温哥华）返回空表＋说明，
  引擎照常走 OSM 树＋冠层极大值，不阻断出图。
"""

import json
import math
import os
import urllib.parse
import urllib.request

_API = ("https://opendata.vancouver.ca/api/explore/v2.1"
        "/catalog/datasets/public-trees/records")
_HERE = os.path.dirname(os.path.abspath(__file__))


def fetch_public_trees(proj, half_w, half_h, log=print):
    """返回 [(x, y, height_m, diameter_cm, name), ...]
    （图框米坐标）；不可用时返回 []。"""
    try:
        lat0, lon0 = proj.inverse(0.0, 0.0)
    except Exception:
        return []
    radius = int(math.hypot(half_w, half_h)) + 60
    cache_dir = os.path.join(_HERE, ".cov-cache")
    key = f"trees-{lat0:.2f}-{lon0:.2f}-{radius // 100}.json"
    cache_path = os.path.join(cache_dir, key)
    raw = None
    if os.path.exists(cache_path):
        try:
            with open(cache_path, encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            raw = None
    if raw is None:
        where = (f"within_distance(geo_point_2d, "
                 f"geom'POINT({lon0:.5f} {lat0:.5f})', "
                 f"{radius}m)")
        raw = []
        off = 0
        try:
            while True:
                q = urllib.parse.urlencode(
                    {"where": where, "limit": 100,
                     "offset": off})
                req = urllib.request.Request(
                    f"{_API}?{q}",
                    headers={"User-Agent": "OriMap/1.0"})
                with urllib.request.urlopen(req,
                                            timeout=30) as r:
                    d = json.load(r)
                for rec in d.get("results", []):
                    gp = rec.get("geo_point_2d") or {}
                    if (rec.get("genus_name") or "") \
                            == "PLANTING":
                        continue
                    if gp.get("lat") is None:
                        continue
                    raw.append([gp["lat"], gp["lon"],
                                rec.get("height_m"),
                                rec.get("diameter_cm"),
                                rec.get("common_name")])
                if len(d.get("results", [])) < 100:
                    break
                off += 100
                if off > 20000:
                    break
        except Exception as e:
            log(f"  市数据：公共树清单拉取失败（{e}），"
                "回退 OSM 树＋冠层极大值")
            return []
        try:
            os.makedirs(cache_dir, exist_ok=True)
            with open(cache_path, "w",
                      encoding="utf-8") as f:
                json.dump(raw, f)
        except Exception:
            pass
    out = []
    for lat, lon, h, dia, name in raw:
        try:
            x, y = proj(lat, lon)
        except Exception:
            continue
        if abs(x) <= half_w + 5 and abs(y) <= half_h + 5:
            out.append((float(x), float(y),
                        h if isinstance(h, (int, float))
                        else None,
                        dia if isinstance(dia, (int, float))
                        else None,
                        name))
    return out
