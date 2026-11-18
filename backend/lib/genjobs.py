"""In-editor base-map generation jobs (local edition v1.6).

The pipeline's step 1 (the standalone generator, ~/orienteering-map)
used to live in a separate program: generate there, download the PNG,
come back here and upload it as the underlay. v1.6 bundles the engine
in the package's `generator/` folder and runs it from station 1
（制作地图） directly:

    POST /api/maps/{id}/generate-base   -> start a job (async)
    GET  /api/generate-jobs/{job_id}    -> status / log tail / result
    GET  /api/generate/available        -> is the engine usable here?

The engine runs in its OWN virtualenv (`generator-venv/`, created by
start_editor.bat on first launch) because its dependency set
(matplotlib / shapely / rasterio …) is much heavier than the editor
backend's. The job itself runs on a worker thread streaming the
engine's stdout into the job record; a small asyncio watcher in the
server lifespan performs the final registration (writing the produced
image into the map document through the same db update the
base-image endpoint performs, plus the scale / contour-interval /
declination sync) on the main loop, so no cross-loop db access ever
happens.

Settings sync sources (all machine-readable engine products, never
image pixels):
  - declination: the .omap export's `declination="…"` attribute
    (full precision), falling back to the engine log line 磁偏角：±x.x°;
  - scale / interval: the -mapqc.json `map` section, falling back to
    the request values.

Availability: the engine folder and its venv must both exist. The
online deployment ships neither, so the endpoints report unavailable
there and the frontend hides the 生成底图 mode entirely.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PACKAGE_DIR = BACKEND_DIR.parent

TIMEOUT_S = 900  # the generator's own web UI allows 15 minutes too
LOG_CAP = 400
KEEP_JOB_DIRS = 5

_lock = threading.Lock()
_jobs: dict[str, dict] = {}


def generator_dir() -> Path:
    env = os.environ.get("ORIMAP_GENERATOR_DIR")
    return Path(env) if env else PACKAGE_DIR / "generator"


def generator_python() -> Path:
    env = os.environ.get("ORIMAP_GENERATOR_PYTHON")
    if env:
        return Path(env)
    venv = PACKAGE_DIR / "generator-venv"
    return venv / ("Scripts/python.exe" if sys.platform.startswith("win") else "bin/python")


def jobs_root() -> Path:
    data = os.environ.get("ORIMAP_DATA_DIR")
    root = (Path(data) if data else PACKAGE_DIR / "data") / "gen-jobs"
    root.mkdir(parents=True, exist_ok=True)
    return root


def availability() -> tuple[bool, str]:
    """(usable, Chinese reason when not)."""
    gdir = generator_dir()
    if not (gdir / "orienteering_map.py").is_file():
        return False, "本地包里没有生成引擎（generator 文件夹缺失）"
    py = generator_python()
    if not py.is_file():
        return False, "生成引擎的运行环境尚未安装（首次启动编辑器时会自动安装，请稍后再试）"
    # The default venv counts as installed only once start_editor.bat
    # has completed the pip install and dropped its marker — a bare
    # venv from an interrupted install must not look usable. An
    # explicitly configured interpreter (tests, development) is
    # trusted as-is.
    if not os.environ.get("ORIMAP_GENERATOR_PYTHON"):
        marker = py.parent.parent / ".orimap-gen-ok"
        if not marker.is_file():
            return False, "生成引擎的运行环境尚未安装完成（首次启动编辑器时会自动安装，请稍后再试）"
    return True, ""


# ---------------------------------------------------------------- parsing

_DECL_OMAP_RE = re.compile(r'declination="([+-]?[0-9]+(?:\.[0-9]+)?)"')
_DECL_LOG_RE = re.compile(r"磁偏角：([+-]?[0-9]+(?:\.[0-9]+)?)°")
_DONE_RE = re.compile(r"完成：(\S+)\.png")


def parse_declination(omap_text: str | None, log_text: str) -> float | None:
    """Declination from the .omap product first (full precision),
    else the engine's own log line. None when neither carries it."""
    if omap_text:
        m = _DECL_OMAP_RE.search(omap_text)
        if m:
            return round(float(m.group(1)), 2)
    m = _DECL_LOG_RE.search(log_text)
    if m:
        return round(float(m.group(1)), 2)
    return None


def parse_done_png(log_text: str) -> str | None:
    m = _DONE_RE.search(log_text)
    return f"{m.group(1)}.png" if m else None


# ---------------------------------------------------------------- jobs

def _new_job(map_id: str, owner_id: str, params: dict) -> dict:
    return {
        "id": uuid.uuid4().hex[:16],
        "map_id": map_id,
        "owner_id": owner_id,
        "status": "queued",
        "params": params,
        "log": [],
        "created_at": time.time(),
        "started_at": None,
        "finished_at": None,
        "result": None,
        "error": None,
        "registered": False,
    }


def running_job() -> dict | None:
    with _lock:
        for job in _jobs.values():
            if job["status"] in ("queued", "running"):
                return job
    return None


def get_job(job_id: str) -> dict | None:
    with _lock:
        return _jobs.get(job_id)


def start_job(map_id: str, owner_id: str, params: dict) -> dict:
    job = _new_job(map_id, owner_id, params)
    with _lock:
        _jobs[job["id"]] = job
    threading.Thread(target=_run_job, args=(job,), daemon=True).start()
    return job


def _append(job: dict, line: str) -> None:
    job["log"].append(line)
    if len(job["log"]) > LOG_CAP:
        del job["log"][: len(job["log"]) - LOG_CAP]


def _run_job(job: dict) -> None:
    params = job["params"]
    job["status"] = "running"
    job["started_at"] = time.time()
    out_dir = jobs_root() / job["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    gdir = generator_dir()
    py = generator_python()
    cmd = [
        str(py), str(gdir / "orienteering_map.py"),
        "--lat", f"{params['lat']:.6f}", "--lon", f"{params['lon']:.6f}",
        "--scale", str(int(params["scale"])),
        "--interval", str(float(params["interval"])),
        "--style", str(params["style"]),
        "--extent-w", str(float(params["extent_w"])),
        "--extent-h", str(float(params["extent_h"])),
        "--no-course",
        # Editor chain (local v1.26): the base is an underlay for the
        # editor's own sheet — body only, no furniture (title band /
        # in-body scale bar / footer). The standalone generator's
        # default stays the full sheet.
        "--body-only",
        "--out", str(out_dir),
    ]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    try:
        proc = subprocess.Popen(
            cmd, cwd=str(gdir), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
        )
    except Exception as e:  # venv python vanished between checks, etc.
        job["status"] = "error"
        job["error"] = f"生成引擎启动失败：{e}"
        job["finished_at"] = time.time()
        return

    def _watchdog() -> None:
        if proc.poll() is None and time.time() - (job["started_at"] or 0) > TIMEOUT_S:
            try:
                proc.kill()
            except Exception:
                pass

    watchdog = threading.Timer(TIMEOUT_S, _watchdog)
    watchdog.daemon = True
    watchdog.start()
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            _append(job, line.rstrip("\n"))
        rc = proc.wait()
    finally:
        watchdog.cancel()
    job["finished_at"] = time.time()
    log_text = "\n".join(job["log"])
    if time.time() - (job["started_at"] or 0) > TIMEOUT_S and rc != 0:
        job["status"] = "error"
        job["error"] = "生成超时（超过 15 分钟），已终止。可以缩小范围后重试。"
        return
    if rc != 0:
        tail = [ln for ln in job["log"] if ln.strip()]
        job["status"] = "error"
        job["error"] = f"生成失败：{tail[-1] if tail else '引擎无输出'}"
        return
    png_rel = parse_done_png(log_text)
    png_path = (Path(png_rel) if png_rel else None)
    if png_path is not None and not png_path.is_absolute():
        png_path = (gdir / png_path).resolve()
    if png_path is None or not png_path.is_file():
        # Fall back to the single PNG in the output dir.
        found = sorted(out_dir.glob("*.png"))
        png_path = found[0] if found else None
    if png_path is None:
        job["status"] = "error"
        job["error"] = "生成失败：引擎没有产出地图图片"
        return
    try:
        data_url = _to_jpeg_data_url(py, png_path)
        # Full-resolution original (local v1.27): the preview above
        # is what the document carries and the sheet renders, but
        # print/export must read the untouched 600 dpi PNG — store
        # it in lib/basestore and carry only its ref. A storage
        # failure degrades to preview-only, never fails the job.
        base_ref = None
        try:
            from lib import basestore

            base_ref = basestore.save_base_file(job["map_id"], png_path)
        except Exception:
            base_ref = None
        stem = png_path.with_suffix("")
        omap_text = None
        omap_path = Path(str(stem) + ".omap")
        if omap_path.is_file():
            omap_text = omap_path.read_text(encoding="utf-8", errors="replace")
        decl = parse_declination(omap_text, log_text)
        scale, interval = int(params["scale"]), float(params["interval"])
        # The base's governing standard (local v1.26): the engine's
        # RESOLVED style (auto is resolved inside the engine), read
        # from the -mapqc.json map section like scale/interval; the
        # fallback mirrors the engine's own auto rule. The editor's
        # sheet footer names this standard — it hardcoded ISOM
        # before, mislabelling every sprint base.
        style = str(params["style"])
        qc_path = Path(str(stem) + "-mapqc.json")
        if qc_path.is_file():
            try:
                qc_map = json.loads(qc_path.read_text(encoding="utf-8")).get("map") or {}
                if qc_map.get("scale"):
                    scale = int(qc_map["scale"])
                if qc_map.get("interval"):
                    interval = float(qc_map["interval"])
                if qc_map.get("style") in ("sprint", "forest"):
                    style = str(qc_map["style"])
            except Exception:
                pass
        if style == "auto":
            style = "sprint" if scale <= 5000 else "forest"
        standard = "ISSprOM 2019-2" if style == "sprint" else "ISOM 2017-2"
        # Survey checklist (local v1.16): the engine writes
        # ``<stem>-survey.json`` next to the sheet. Normalise its
        # items into the field-survey package shape here so the map
        # document (via the registration watcher) and the job result
        # both carry them — station 2's 「发送实勘文件」 assembles
        # the phone package from the document.
        survey_items: list[dict] = []
        survey_path = Path(str(stem) + "-survey.json")
        if survey_path.is_file():
            try:
                raw_items = json.loads(survey_path.read_text(encoding="utf-8")).get("items") or []
                for i, it in enumerate(raw_items):
                    if not isinstance(it, dict) or it.get("lat") is None or it.get("lon") is None:
                        continue
                    survey_items.append({
                        "id": f"s{i + 1}",
                        "type": str(it.get("type") or "核勘项"),
                        "lat": float(it["lat"]),
                        "lon": float(it["lon"]),
                        "grade": str(it.get("grade") or ""),
                        "priority": str(it.get("priority") or "普通"),
                        "reason": str(it.get("reason") or "")[:220],
                    })
            except Exception:
                survey_items = []
    except Exception as e:
        job["status"] = "error"
        job["error"] = f"生成完成但结果处理失败：{e}"
        return
    job["result"] = {
        "base_image": data_url,
        "base_image_ref": base_ref,
        "declination": decl,
        "scale": scale,
        "interval": interval,
        "standard": standard,
        # Geographic anchor (v1.7): everything a field photo's GPS
        # projection needs — the frame centre/extent from the job
        # parameters, the scale the sheet was actually rendered at,
        # and the declination the engine rotated by (the same value
        # synced into the document's declination field).
        "anchor": {
            "lat": float(params["lat"]),
            "lon": float(params["lon"]),
            "extent_w": float(params["extent_w"]),
            "extent_h": float(params["extent_h"]),
            "scale": scale,
            "declination": decl,
        },
        "survey_items": survey_items,
    }
    job["status"] = "done"
    _prune_job_dirs()


_CONVERT_SNIPPET = (
    "import sys\n"
    "from PIL import Image\n"
    "im = Image.open(sys.argv[1]).convert('RGB')\n"
    "im.thumbnail((2400, 2400))\n"
    "im.save(sys.argv[2], 'JPEG', quality=85)\n"
)


def _to_jpeg_data_url(venv_python: Path, png_path: Path) -> str:
    """Mirror the upload path's storage form (fileToDataUrl): JPEG,
    longest side <= 2400 px, quality 0.85 — produced with the engine
    venv's Pillow (a matplotlib dependency, always present there)."""
    jpg_path = png_path.with_suffix(".base.jpg")
    proc = subprocess.run(
        [str(venv_python), "-c", _CONVERT_SNIPPET, str(png_path), str(jpg_path)],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0 or not jpg_path.is_file():
        raise RuntimeError(f"图片转换失败：{(proc.stderr or '').strip()[-200:]}")
    raw = jpg_path.read_bytes()
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


def _prune_job_dirs() -> None:
    try:
        dirs = sorted(
            (d for d in jobs_root().iterdir() if d.is_dir()),
            key=lambda d: d.stat().st_mtime, reverse=True,
        )
        for old in dirs[KEEP_JOB_DIRS:]:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass


def job_view(job: dict) -> dict:
    now = time.time()
    end = job["finished_at"] or now
    start = job["started_at"] or job["created_at"]
    return {
        "job_id": job["id"],
        "map_id": job["map_id"],
        "status": job["status"],
        "log_tail": job["log"][-12:],
        "elapsed_s": round(end - start, 1),
        "result": job["result"] if job["status"] == "done" else None,
        "error": job["error"] if job["status"] == "error" else None,
    }


# ------------------------------------------------------- registration

async def registration_watcher() -> None:
    """Runs on the server's event loop (local mode only): when a job
    finishes, write its product into the map document — the same
    $set the base-image endpoint performs, plus the settings sync —
    so the base map is registered even if the browser tab has gone.
    The frontend merges the same values into its editing state when
    it sees the job complete (its autosave never carries base_image,
    so the two writes cannot fight)."""
    from lib.db import db
    from models.maps import utcnow

    while True:
        try:
            with _lock:
                pending = [
                    j for j in _jobs.values()
                    if j["status"] == "done" and not j["registered"] and j["result"]
                ]
            for job in pending:
                r = job["result"]
                sets: dict = {
                    "base_image": r["base_image"],
                    "base_image_ref": r.get("base_image_ref"),
                    "has_base_image": True,
                    "scale": r["scale"],
                    "contour_interval": r["interval"],
                    # local v1.26: the sheet footer's standard line
                    # follows the base (older job records lack it).
                    "base_standard": r.get("standard"),
                    "updated_at": utcnow(),
                }
                # A fresh base lands unrotated. If the document's
                # map body was rotated at the layout station (local
                # v1.9), turn every vector layer back by the same
                # angle here too, so even a closed tab leaves an
                # aligned document (the open editor performs the
                # identical un-rotation on its own copy and its
                # autosave wins — the two results agree). Mirrors
                # frontend lib/sheetOps.rotateMapBody minus the
                # cosmetic re-centring, which does not affect the
                # base↔vector alignment.
                try:
                    doc = await db.maps.find_one({"id": job["map_id"]})
                except Exception:
                    doc = None
                rot = 0.0
                if doc:
                    bt_doc = doc.get("base_transform") or {}
                    try:
                        rot = float(bt_doc.get("rotation") or 0)
                    except (TypeError, ValueError):
                        rot = 0.0
                if doc and rot:
                    import math as _math

                    cx = float(doc.get("width") or 0) / 2.0
                    cy = float(doc.get("height") or 0) / 2.0
                    rad = _math.radians(-rot)
                    cos_r, sin_r = _math.cos(rad), _math.sin(rad)

                    def _rp(x: float, y: float):
                        dx, dy = x - cx, y - cy
                        return [cx + dx * cos_r - dy * sin_r, cy + dx * sin_r + dy * cos_r]

                    sets["features"] = [
                        {**f, "points": [_rp(float(p[0]), float(p[1])) for p in (f.get("points") or [])]}
                        for f in (doc.get("features") or [])
                    ]
                    sets["controls"] = [
                        {**c, "x": _rp(float(c.get("x") or 0), float(c.get("y") or 0))[0],
                         "y": _rp(float(c.get("x") or 0), float(c.get("y") or 0))[1]}
                        for c in (doc.get("controls") or [])
                    ]
                    sets["whiteout_strokes"] = [
                        {**s, "points": [_rp(float(p[0]), float(p[1])) for p in (s.get("points") or [])]}
                        for s in (doc.get("whiteout_strokes") or [])
                    ]
                    sets["photos"] = [
                        ({**ph, "x": _rp(float(ph["x"]), float(ph["y"]))[0],
                          "y": _rp(float(ph["x"]), float(ph["y"]))[1]}
                         if ph.get("x") is not None and ph.get("y") is not None else ph)
                        for ph in (doc.get("photos") or [])
                    ]
                    sets["base_transform"] = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "rotation": 0.0}
                if r.get("declination") is not None:
                    sets["declination"] = r["declination"]
                if r.get("anchor"):
                    # The new base map redefines the sheet's
                    # geography: field photos (v1.7) project through
                    # this anchor. Written with the same $set so a
                    # closed tab still leaves a fully anchored map.
                    sets["geo_anchor"] = r["anchor"]
                if r.get("survey_items") is not None:
                    # The checklist belongs to THIS base map: a
                    # regeneration replaces it wholesale (v1.16).
                    sets["survey_items"] = r["survey_items"]
                await db.maps.update_one({"id": job["map_id"]}, {"$set": sets})
                job["registered"] = True
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(1)
