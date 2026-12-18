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

import hashlib
import json
import math
import os
import urllib.parse
import urllib.request

_API = ("https://opendata.vancouver.ca/api/explore/v2.1"
        "/catalog/datasets/public-trees/records")
_HERE = os.path.dirname(os.path.abspath(__file__))
_MANIFEST = os.path.join(_HERE, "cache-manifest.json")


def _verify_cache_snapshot(cache_path, key, lat0, lon0, radius,
                           log):
    """树缓存三守卫（发布后补强批·丁，2026-12-04）：来源/日期
    登记、SHA-256、适用范围。登记册＝随包 cache-manifest.json
    （与 reference/qe-config.md §1 树清单行同值）。未登记者、
    哈希不符者、范围（帧心 0.01° 格＋半径百米档）不匹配者一律
    返回 False——调用方不得套用该缓存，日志明示后走既有联网
    拉取/失败回退口径；校验通过/不符均打印快照标识、登记日期
    与校验结果。"""
    try:
        with open(_MANIFEST, encoding="utf-8") as f:
            manifest = json.load(f)
    except Exception as e:
        log(f"  市数据：树缓存登记册 cache-manifest.json 读取"
            f"失败（{e}），缓存 {key} 不予套用")
        return False
    entry = (manifest.get("snapshots") or {}).get(key)
    if not entry:
        log(f"  市数据：树缓存 {key} 未在 cache-manifest.json "
            "登记，不予套用（防未登记/过期快照静默套用）")
        return False
    centre = entry.get("frame_centre_latlon") or []
    if (len(centre) != 2
            or f"{centre[0]:.2f}" != f"{lat0:.2f}"
            or f"{centre[1]:.2f}" != f"{lon0:.2f}"
            or entry.get("radius_bucket_100m") != radius // 100):
        log(f"  市数据：树缓存 {key} 适用范围不匹配（请求帧心 "
            f"{lat0:.2f},{lon0:.2f} 半径档 {radius // 100} ≠ 登记 "
            f"帧心 {centre} 半径档 "
            f"{entry.get('radius_bucket_100m')}），不予套用")
        return False
    h = hashlib.sha256()
    with open(cache_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    actual = h.hexdigest()
    expected = entry.get("sha256") or ""
    ok = actual == expected
    log(f"  市数据：公共树缓存快照 {key}（来源 "
        f"{entry.get('source')}；登记日期 "
        f"{entry.get('snapshot_date')}；登记 "
        f"{entry.get('records')} 条）SHA-256 校验"
        f"{'通过' if ok else '不符'}"
        f"（实测 {actual[:16]}…／登记 {expected[:16]}…）")
    if not ok:
        log("  市数据：缓存快照哈希不符，不予套用，改走联网"
            "拉取；拉取失败按既有口径明示并回退 OSM 树＋"
            "冠层极大值")
    return ok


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
        # 三守卫校验通过才许套用缓存；不符/未登记/范围不匹配
        # 时 raw 保持 None，走下方既有联网拉取（失败明示回退）。
        if _verify_cache_snapshot(cache_path, key, lat0, lon0,
                                   radius, log):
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
