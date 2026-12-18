"""统一瓦片服务（tile_service）。

把影像瓦片获取收敛到一条统一链：按需后台下载＋本地分瓦片
缓存＋下载即登记（来源/日期/SHA-256 进登记册）＋哈希变化明示。

登记册：CACHE_ROOT/tile-manifest.json
  {"entries": {key: {provider, tile, source, url, origin,
                      fetched_at, sha256, bytes, first_seen,
                      changed_at?}}}
  key = f"{provider}/{tile}"

CACHE_ROOT：env ORIMAP_TILE_CACHE 优先，否则模块同目录
.tile-cache/。
"""

import hashlib
import io
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

Z_ESRI = 19
ESRI_TILE_URL = ("https://server.arcgisonline.com/ArcGIS/rest/services/"
                 "World_Imagery/MapServer/tile/{z}/{y}/{x}")
ESRI_SOURCE = "Esri World Imagery"
_UA = {"User-Agent": "Mozilla/5.0"}
_BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                             "AppleWebKit/537.36 (KHTML, like Gecko) "
                             "Chrome/120.0 Safari/537.36"}

COV_SOURCE = "City of Vancouver Orthophoto 2022 (7.5cm)"
COV_API = ("https://opendata.vancouver.ca/api/explore/v2.1/catalog/"
           "datasets/orthophoto-imagery-2022/records")
COV_ZIP_URL = "https://webtransfer.vancouver.ca/opendata/2022sid/{name}.zip"


def _cache_root():
    d = os.environ.get("ORIMAP_TILE_CACHE")
    if d:
        return Path(d)
    return Path(__file__).parent / ".tile-cache"


CACHE_ROOT = _cache_root()
MANIFEST = CACHE_ROOT / "tile-manifest.json"

_lock = threading.Lock()


def _now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(
        timespec="seconds")


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_manifest(log=print):
    """读登记册；损坏时备份重建并 log 明示。返回 dict。"""
    if not MANIFEST.exists():
        return {"entries": {}}
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(
                data.get("entries"), dict):
            raise ValueError("登记册结构异常（缺 entries）")
        return data
    except Exception as e:
        backup = MANIFEST.with_suffix(
            f".corrupt-{datetime.now().strftime('%Y%m%d%H%M%S')}.json")
        try:
            shutil.copy2(MANIFEST, backup)
        except Exception:
            pass
        try:
            log(f"  瓦片登记册损坏（{e}），已备份至 {backup.name} 并重建")
        except Exception:
            pass
        return {"entries": {}}


def _save_manifest(data):
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(MANIFEST)


def register_file(provider, tile_id, path, source, url=None,
                  origin="download", log=print):
    """登记一个瓦片/影像文件：算 SHA-256 并写入登记册。

    - 无此条 → 新增（fetched_at=当前 ISO 时间，first_seen 同）。
    - 已有且哈希相同 → 返回原条（不改 fetched_at）。
    - 已有但哈希不同 → log 打 ⚠「影像已变」，更新条目
      （保留 first_seen，记 changed_at）。
    返回 entry dict。
    """
    path = Path(path)
    sha = _sha256_file(path)
    size = path.stat().st_size
    tile = str(tile_id)
    key = f"{provider}/{tile}"
    with _lock:
        data = _load_manifest(log=log)
        entries = data.setdefault("entries", {})
        old = entries.get(key)
        now = _now_iso()
        if old is not None and old.get("sha256") == sha:
            return old
        if old is not None:
            try:
                log(f"  ⚠ 影像已变：{key} 哈希由 "
                    f"{(old.get('sha256') or '')[:16]}… 变为 "
                    f"{sha[:16]}…，登记册已更新")
            except Exception:
                pass
            entry = dict(old)
            entry.update({
                "provider": provider, "tile": tile,
                "source": source, "url": url,
                "origin": origin, "fetched_at": now,
                "sha256": sha, "bytes": size,
                "changed_at": now,
            })
            entry.setdefault("first_seen", old.get("fetched_at", now))
            entries[key] = entry
            _save_manifest(data)
            return entry
        entry = {
            "provider": provider, "tile": tile,
            "source": source, "url": url,
            "origin": origin, "fetched_at": now,
            "first_seen": now,
            "sha256": sha, "bytes": size,
        }
        entries[key] = entry
        _save_manifest(data)
        return entry


def manifest_entry(provider, tile_id):
    """只读查登记册条目（无则 None），不触发登记。"""
    with _lock:
        data = _load_manifest(log=lambda *a: None)
    return (data.get("entries") or {}).get(f"{provider}/{tile_id}")


def tiles_fingerprint(provider_tile_pairs):
    """参与瓦片登记哈希的聚合 sha256。

    provider_tile_pairs: [(provider, tile_id), ...]，按给定顺序
    把各条 sha256（缺登记者记空串）拼接后取 sha256。
    """
    h = hashlib.sha256()
    with _lock:
        data = _load_manifest(log=lambda *a: None)
    entries = data.get("entries") or {}
    for provider, tile_id in provider_tile_pairs:
        e = entries.get(f"{provider}/{tile_id}") or {}
        h.update(f"{provider}/{tile_id}:{e.get('sha256') or ''}\n"
                 .encode("utf-8"))
    return h.hexdigest()


def esri_tile_path(z, x, y):
    return CACHE_ROOT / "esri-z19" / f"{x}-{y}.jpg"


def esri_tile_id(x, y):
    return f"{x}-{y}"


def esri_tile_url(z, x, y):
    return ESRI_TILE_URL.format(z=z, y=y, x=x)


def _download_esri_tile(args):
    x, y, log = args
    z = Z_ESRI
    url = esri_tile_url(z, x, y)
    path = esri_tile_path(z, x, y)
    try:
        req = urllib.request.Request(url, headers=_UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
        # 落盘前校验能被 PIL 打开
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        im.load()
        im.convert("RGB")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp.jpg")
        tmp.write_bytes(raw)
        tmp.replace(path)
        register_file("esri-z19", esri_tile_id(x, y), path,
                      source=ESRI_SOURCE, url=url,
                      origin="download", log=log)
        return (x, y, None)
    except Exception as e:
        return (x, y, f"{type(e).__name__}: {e}")


class TileJob:
    """Esri 瓦片后台下载任务。"""

    def __init__(self):
        self.result = {"downloaded": 0, "hits": 0,
                       "failed": [], "total": 0}
        self._done = 0
        self._total = 0
        self._lock = threading.Lock()
        self._thread = None
        self._log = print

    # -- 启动 --
    @classmethod
    def ensure_esri_async(cls, xa, ya, xb, yb, log=print):
        job = cls()
        job._log = log
        coords = [(tx, ty) for ty in range(ya, yb + 1)
                  for tx in range(xa, xb + 1)]
        job._total = len(coords)
        job.result["total"] = len(coords)

        def _run():
            to_fetch = []
            hits = 0
            for (tx, ty) in coords:
                p = esri_tile_path(Z_ESRI, tx, ty)
                ok = False
                if p.exists():
                    try:
                        from PIL import Image
                        im = Image.open(p)
                        im.load()
                        ok = True
                    except Exception:
                        ok = False
                if ok:
                    try:
                        register_file(
                            "esri-z19", esri_tile_id(tx, ty), p,
                            source=ESRI_SOURCE,
                            url=esri_tile_url(Z_ESRI, tx, ty),
                            origin="cache", log=log)
                    except Exception:
                        pass
                    hits += 1
                    with job._lock:
                        job._done += 1
                else:
                    to_fetch.append((tx, ty))
            downloaded = 0
            failed = []
            if to_fetch:
                with ThreadPoolExecutor(max_workers=16) as ex:
                    futs = {ex.submit(_download_esri_tile,
                                      (tx, ty, log)): (tx, ty)
                            for (tx, ty) in to_fetch}
                    for fut in as_completed(futs):
                        tx, ty, err = fut.result()
                        if err is None:
                            downloaded += 1
                        else:
                            failed.append((tx, ty, err))
                        with job._lock:
                            job._done += 1
            job.result = {"downloaded": downloaded, "hits": hits,
                          "failed": failed, "total": len(coords)}

        job._thread = threading.Thread(target=_run, daemon=True)
        job._thread.start()
        return job

    # -- 等待 --
    def wait(self):
        if self._thread is None:
            return self.result
        last_log = time.monotonic()
        while self._thread.is_alive():
            self._thread.join(timeout=1.0)
            if self._thread.is_alive() and \
                    time.monotonic() - last_log >= 10.0:
                with self._lock:
                    done = self._done
                try:
                    self._log(f"  瓦片下载中… {done}/{self._total}")
                except Exception:
                    pass
                last_log = time.monotonic()
        return self.result

    @classmethod
    def ensure_esri(cls, xa, ya, xb, yb, log=print):
        job = cls.ensure_esri_async(xa, ya, xb, yb, log=log)
        job.wait()
        return job


def ensure_esri_async(xa, ya, xb, yb, log=print):
    return TileJob.ensure_esri_async(xa, ya, xb, yb, log=log)


def ensure_esri(xa, ya, xb, yb, log=print):
    return TileJob.ensure_esri(xa, ya, xb, yb, log=log)


# ------------------------------------------------------------------
# City of Vancouver Orthophoto 2022
# ------------------------------------------------------------------

def _engine_root():
    return Path(__file__).parent


def cov_local_tiles(log=print):
    """扫本地归档 geotiff 并逐个登记，返回 Path 列表。"""
    gdir = _engine_root() / "datasets" / "cov-ortho-2022" / "geotiff"
    out = []
    if not gdir.exists():
        log(f"  CoV 正射：本地归档目录不存在（{gdir}）")
        return out
    for p in sorted(gdir.glob("*.tif")):
        try:
            register_file("cov2022", p.name, p, source=COV_SOURCE,
                          url=None, origin="local-archive", log=log)
        except Exception as e:
            log(f"  CoV 正射：登记 {p.name} 失败（{e}）")
        out.append(p)
    return out


def cov_facet_names(lon0, lat0, lon1, lat1, log=print):
    """经门户 API 取与 bbox 相交的瓦片名列表；失败返回 []。"""
    where = (f"intersects(geom, geom'POLYGON(({lon0} {lat0}, "
             f"{lon1} {lat0}, {lon1} {lat1}, {lon0} {lat1}, "
             f"{lon0} {lat0}))')")
    q = urllib.parse.urlencode(
        {"where": where, "limit": 100, "select": "name"})
    url = f"{COV_API}?{q}"
    try:
        req = urllib.request.Request(url, headers=_UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        names = [row["name"] for row in data.get("results", [])
                 if row.get("name")]
        return names
    except Exception as e:
        log(f"  CoV 正射：门户 API 查询失败（{e}），瓦片名列表为空")
        return []


def cov_try_download(names, log=print):
    """逐名尝试下载 MrSID zip；返回 {name: status}。"""
    out = {}
    dest_dir = CACHE_ROOT / "cov2022"
    dest_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        url = COV_ZIP_URL.format(name=name)
        zpath = dest_dir / f"{name}.zip"
        status = None
        try:
            req = urllib.request.Request(url, headers=_BROWSER_UA)
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
            tmp = zpath.with_suffix(".tmp.zip")
            tmp.write_bytes(raw)
            tmp.replace(zpath)
            register_file("cov2022", f"{name}.zip", zpath,
                          source=COV_SOURCE, url=url,
                          origin="download", log=log)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                status = "http_403_blocked"
            else:
                status = f"http_{e.code}"
            log(f"  CoV 正射：下载 {name} 失败（{status}）")
            out[name] = status
            continue
        except Exception as e:
            status = f"error:{type(e).__name__}: {e}"
            log(f"  CoV 正射：下载 {name} 失败（{status}）")
            out[name] = status
            continue
        # 下载成功 → 尝试解码
        cmd_tpl = os.environ.get("ORIMAP_MRSID_DECODE_CMD")
        if not cmd_tpl:
            out[name] = "downloaded_decode_unavailable"
            log(f"  CoV 正射：{name}.zip 已下载并登记，但 "
                f"decode_unavailable（未设 ORIMAP_MRSID_DECODE_CMD）")
            continue
        tif_dir = dest_dir / "geotiff"
        tif_dir.mkdir(parents=True, exist_ok=True)
        tif_path = tif_dir / f"{name}.tif"
        cmd = cmd_tpl.replace("{zip}", str(zpath)).replace(
            "{out}", str(tif_path))
        try:
            res = subprocess.run(cmd, shell=True, timeout=600,
                                 capture_output=True, text=True)
            if res.returncode == 0 and tif_path.exists():
                register_file("cov2022", f"{name}.tif", tif_path,
                              source=COV_SOURCE, url=url,
                              origin="download", log=log)
                out[name] = "downloaded_decoded"
            else:
                out[name] = (f"downloaded_decode_failed:"
                             f"rc={res.returncode}")
                log(f"  CoV 正射：{name} 解码失败"
                    f"（rc={res.returncode}）")
        except Exception as e:
            out[name] = f"downloaded_decode_failed:{e}"
            log(f"  CoV 正射：{name} 解码异常（{e}）")
    return out
