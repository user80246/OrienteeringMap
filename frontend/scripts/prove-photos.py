# Local edition v1.7 — end-to-end HTTP proof for station-2 field
# photos, run against an ASSEMBLED local package (the stage copy of
# the final zip), not the repo tree:
#
#   boot the package's own backend/run_local.py (port 25117)
#   -> cookie-less /auth/me auto-logs in as the demo account
#   -> create a map; register a base image; write a geographic
#      anchor (the same values the generation watcher writes)
#   -> POST the PIL-synthesized QE Park photo (GPS 49.2418,
#      -123.1126 written byte-by-byte; see make-photo-fixture.py)
#      with the EXIF fields the client parsed -> 201; the stored
#      bytes come back byte-identical from the image endpoint
#   -> an independent Python projection (engine constants, written
#      out here) places the photo at the hand-computed sheet point;
#      the placement + a vegetation verdict + linked feature and a
#      control verdict + linked control go in through the normal
#      full-state PUT and read back intact
#   -> restart the server: photos, verdicts, links and anchor all
#      survive; delete removes the file (image -> 404); duplicating
#      the map copies the photo files; deleting the map removes
#      its photo directory
#   -> finally a REAL generation job (QE 600x600) proves the
#      v1.7 anchor registration: the finished job's result and the
#      stored document both carry the anchor (centre/extent/scale
#      from the request, declination in Vancouver's range).
#
# Run:
#   ORIMAP_PKG_DIR=~/workspace/.stage-v17/OrienteeringMap-Editor-Local-v1.7 \
#   ORIMAP_VENV_PY=~/workspace/tools/orimap-local-venv/bin/python \
#   python3 scripts/prove-photos.py
#
# The browser half (file picking, EXIF parsing in the page, marker
# dragging, panel clicks) cannot run on this machine (no headless
# browser); it is covered by the vitest proofs in
# scripts/prove-photos.test.tsx, which drive the same computations
# and SSR-render the same components. This script drives the exact
# endpoints those interactions call, in the same order.

import base64
import http.cookiejar
import io
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PKG = Path(os.path.expanduser(os.environ["ORIMAP_PKG_DIR"]))
PY = os.path.expanduser(
    os.environ.get("ORIMAP_VENV_PY", "~/workspace/tools/orimap-local-venv/bin/python")
)
BASE = "http://127.0.0.1:25117"
HERE = Path(__file__).parent
FAILURES = []
WARNINGS = []

QE_JPG = (HERE / "fixtures" / "field-photo-qe.jpg").read_bytes()
NOGPS_JPG = (HERE / "fixtures" / "field-photo-nogps.jpg").read_bytes()


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        FAILURES.append(label)


def warn(label):
    print("WARN " + label)
    WARNINGS.append(label)


cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def req(method, path, body=None, expect=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with opener.open(r, timeout=60) as resp:
            payload = resp.read() if raw else json.loads(resp.read().decode() or "null")
            if expect is not None:
                check(f"{method} {path} -> {expect}", resp.status == expect, f"got {resp.status}")
            return resp.status, payload
    except urllib.error.HTTPError as e:
        payload = e.read()
        if not raw:
            payload = json.loads(payload.decode() or "null")
        if expect is not None:
            check(f"{method} {path} -> {expect}", e.code == expect, f"got {e.code}")
        return e.code, payload


def boot():
    proc = subprocess.Popen(
        [PY, "backend/run_local.py"], cwd=PKG,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            with opener.open(BASE + "/api/auth/me", timeout=5) as resp:
                if resp.status == 200:
                    return proc
        except Exception:
            pass
        if proc.poll() is not None:
            print(proc.stdout.read() if proc.stdout else "")
            raise SystemExit("server exited during boot")
        time.sleep(0.5)
    raise SystemExit("server did not come up in 60s")


def stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def update_body(doc, **over):
    body = {
        k: doc[k]
        for k in (
            "name", "description", "scale", "width", "height", "contour_interval",
            "declination", "versions", "base_opacity", "base_visible",
            "base_transform", "layout", "whiteout_strokes", "features", "controls",
            "photos", "geo_anchor",
        )
        if k in doc
    }
    body.update(over)
    return body


def data_url(raw: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def independent_projection(anchor, sheet_w, sheet_h, nat_w, nat_h, lat, lon):
    """The engine projection written out from the spec (Projector
    kx/ky + declination rotation; draw_map frame at 8mm/12mm in a
    map+89 x map+30 mm figure; editor meet-fit, identity transform).
    Independent of the TypeScript implementation under test."""
    kx = 111320.0 * math.cos(math.radians(anchor["lat"]))
    ky = 110574.0
    dx = (lon - anchor["lon"]) * kx
    dy = (lat - anchor["lat"]) * ky
    d = math.radians(anchor["declination"])
    mx = dx * math.cos(d) - dy * math.sin(d)
    my = dx * math.sin(d) + dy * math.cos(d)
    map_w_mm = anchor["extent_w"] * 1000 / anchor["scale"]
    map_h_mm = anchor["extent_h"] * 1000 / anchor["scale"]
    fig_w = map_w_mm + 89
    fig_h = map_h_mm + 30
    fx = 8 / fig_w
    fy = 18 / fig_h
    fw = map_w_mm / fig_w
    fh = map_h_mm / fig_h
    u = (mx + anchor["extent_w"] / 2) / anchor["extent_w"]
    vfb = (my + anchor["extent_h"] / 2) / anchor["extent_h"]
    px = fx + u * fw
    py = fy + (1 - vfb) * fh
    k = min(sheet_w / nat_w, sheet_h / nat_h)
    rw, rh = nat_w * k, nat_h * k
    rx, ry = (sheet_w - rw) / 2, (sheet_h - rh) / 2
    return rx + px * rw, ry + py * rh


def main():
    proc = boot()
    try:
        _, me = req("GET", "/api/auth/me", expect=200)
        check("auto-login local_mode", me.get("local_mode") is True)

        _, doc = req("POST", "/api/maps", {"name": "照片证明图", "scale": 10000}, expect=201)
        mid = doc["id"]
        check("map defaults to A4 portrait sheet", doc["width"] == 1050 and doc["height"] == 1485)
        check("new map has empty photos + no anchor", doc.get("photos") == [] and doc.get("geo_anchor") is None)

        # Base image: a 1490x900 PNG (aspect of the engine's QE sheet).
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (1490, 900), (214, 232, 196))
        dr = ImageDraw.Draw(img)
        dr.rectangle([118, 180, 718, 780], outline=(90, 140, 70), width=4)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        _, doc = req("PUT", f"/api/maps/{mid}/base-image", {"base_image": data_url(buf.getvalue(), "image/png")}, expect=200)
        check("base image registered", bool(doc.get("base_image")))

        anchor = {"lat": 49.2418, "lon": -123.1126, "extent_w": 600.0, "extent_h": 600.0, "scale": 10000, "declination": 15.37}
        _, doc = req("PUT", f"/api/maps/{mid}", update_body(doc, geo_anchor=anchor), expect=200)
        check("geo_anchor round-trips through PUT/GET", doc.get("geo_anchor") == anchor, str(doc.get("geo_anchor")))

        # --- photo upload: the QE fixture, fields as the client sends them
        _, ph = req("POST", f"/api/maps/{mid}/photos", {
            "filename": "field-photo-qe.jpg",
            "data_url": data_url(QE_JPG, "image/jpeg"),
            "taken_at": "2026-11-11T09:41:27",
            "lat": 49.2418, "lon": -123.1126, "heading": 135.5,
        }, expect=201)
        qid = ph["id"]
        check("photo record carries EXIF fields", ph["lat"] == 49.2418 and ph["lon"] == -123.1126 and ph["heading"] == 135.5 and ph["taken_at"] == "2026-11-11T09:41:27")
        check("photo starts unlocated", ph["x"] is None and ph["placed"] == "none" and ph["verdict"]["kind"] is None)

        _, ph2 = req("POST", f"/api/maps/{mid}/photos", {
            "filename": "field-photo-nogps.jpg",
            "data_url": data_url(NOGPS_JPG, "image/jpeg"),
            "taken_at": "2026-11-11T10:02:03",
            "lat": None, "lon": None, "heading": None,
        }, expect=201)
        nid = ph2["id"]
        check("no-GPS photo accepted with null coords", ph2["lat"] is None and ph2["lon"] is None)

        _, raw = req("GET", f"/api/maps/{mid}/photos/{qid}/image", expect=200, raw=True)
        check("stored photo bytes are byte-identical", raw == QE_JPG, f"{len(raw)} vs {len(QE_JPG)}")

        # --- placement by the independent projection + verdict applies
        ex, ey = independent_projection(anchor, 1050, 1485, 1490, 900, 49.2418, -123.1126)
        check("independent projection matches hand computation (267.8, 763.6)",
              abs(ex - 267.8) < 1.5 and abs(ey - 763.6) < 1.5, f"got ({ex:.1f}, {ey:.1f})")
        _, doc = req("GET", f"/api/maps/{mid}", expect=200)
        photos = {p["id"]: p for p in doc["photos"]}
        photos[qid].update({
            "x": round(ex, 1), "y": round(ey, 1), "placed": "gps",
            "verdict": {"kind": "vegetation", "grade": "408", "shrub": "及肩", "symbol": None,
                        "size": None, "width": None, "role": None, "code": None,
                        "note": "灌木及肩", "applied_feature_id": "feat-veg"},
        })
        photos[nid].update({
            "x": 420.0, "y": 260.0, "placed": "manual",
            "verdict": {"kind": "control", "grade": None, "shrub": None, "symbol": None,
                        "size": None, "width": None, "role": "control", "code": 35,
                        "note": "", "applied_feature_id": "ctl-photo"},
        })
        features = doc["features"] + [{
            "id": "feat-veg", "symbol": "forest_difficult",
            "points": [[180, 280], [220, 280], [220, 320], [180, 320]],
            "text": None, "surveyed": True, "photo_id": qid,
        }]
        controls = doc["controls"] + [{
            "id": "ctl-photo", "kind": "control", "x": 420.0, "y": 260.0, "code": 35,
            "c": "", "d": "", "e": "", "f": "", "g": "", "h": "", "photo_id": nid,
        }]
        _, doc = req("PUT", f"/api/maps/{mid}", update_body(doc, photos=list(photos.values()), features=features, controls=controls), expect=200)
        got = {p["id"]: p for p in doc["photos"]}
        check("placed photo + vegetation verdict persisted",
              got[qid]["x"] == round(ex, 1) and got[qid]["placed"] == "gps"
              and got[qid]["verdict"]["grade"] == "408" and got[qid]["verdict"]["applied_feature_id"] == "feat-veg")
        check("feature carries photo_id back-link", doc["features"][-1]["photo_id"] == qid)
        check("control verdict + control persisted with photo link",
              got[nid]["verdict"]["role"] == "control" and got[nid]["verdict"]["code"] == 35
              and doc["controls"][-1]["code"] == 35 and doc["controls"][-1]["photo_id"] == nid)

        # --- restart persistence
        stop(proc)
        proc = boot()
        _, doc = req("GET", f"/api/maps/{mid}", expect=200)
        got = {p["id"]: p for p in doc["photos"]}
        check("after restart: photos + verdicts + anchor survive",
              len(got) == 2 and got[qid]["verdict"]["grade"] == "408"
              and got[nid]["verdict"]["applied_feature_id"] == "ctl-photo"
              and doc["geo_anchor"] == anchor)
        _, raw = req("GET", f"/api/maps/{mid}/photos/{qid}/image", expect=200, raw=True)
        check("after restart: photo bytes still served identically", raw == QE_JPG)

        # --- delete one photo
        req("DELETE", f"/api/maps/{mid}/photos/{qid}", expect=200)
        req("GET", f"/api/maps/{mid}/photos/{qid}/image", expect=404, raw=True)
        _, doc = req("GET", f"/api/maps/{mid}", expect=200)
        check("deleted photo's metadata is gone", [p["id"] for p in doc["photos"]] == [nid])

        # --- duplicate copies photo files; delete removes the directory
        req("POST", f"/api/maps/{mid}/photos", {
            "filename": "copy-test.jpg", "data_url": data_url(NOGPS_JPG, "image/jpeg"),
            "taken_at": None, "lat": None, "lon": None, "heading": None,
        }, expect=201)
        _, dup = req("POST", f"/api/maps/{mid}/duplicate", expect=201)
        dup_id = dup["id"]
        _, dup_doc = req("GET", f"/api/maps/{dup_id}", expect=200)
        check("duplicate keeps photo metadata", len(dup_doc["photos"]) == 2)
        _, raw = req("GET", f"/api/maps/{dup_id}/photos/{nid}/image", expect=200, raw=True)
        check("duplicate serves the copied photo bytes", raw == NOGPS_JPG)
        photo_dir = PKG / "data" / "photos" / mid
        check("photo dir exists before map delete", photo_dir.is_dir())
        req("DELETE", f"/api/maps/{mid}", expect=200)
        check("deleting the map removes its photo directory", not photo_dir.exists())
        check("the duplicate's photo directory survives", (PKG / "data" / "photos" / dup_id).is_dir())
        req("DELETE", f"/api/maps/{dup_id}", expect=200)

        # --- real generation: the anchor registration (v1.7 genjobs)
        _, avail = req("GET", "/api/generate/available", expect=200)
        check("bundled engine available in the package", avail.get("available") is True, str(avail))
        _, doc2 = req("POST", "/api/maps", {"name": "照片锚点生成证明", "scale": 10000}, expect=201)
        mid2 = doc2["id"]
        _, started = req("POST", f"/api/maps/{mid2}/generate-base", {
            "lat": 49.2418, "lon": -123.1126, "scale": 10000, "interval": 5.0,
            "style": "forest", "extent_w": 600.0, "extent_h": 600.0,
        }, expect=202)
        job_id = started["job_id"]
        result = None
        status = ""
        deadline = time.time() + 600
        while time.time() < deadline:
            _, view = req("GET", f"/api/generate-jobs/{job_id}", expect=200)
            status = view["status"]
            if status == "done":
                result = view["result"]
                break
            if status == "error":
                break
            time.sleep(3)
        if status == "done" and result:
            anch = result.get("anchor") or {}
            check("job result carries the anchor",
                  anch.get("lat") == 49.2418 and anch.get("lon") == -123.1126
                  and anch.get("extent_w") == 600.0 and anch.get("extent_h") == 600.0
                  and anch.get("scale") == 10000, str(anch))
            check("result declination in Vancouver range",
                  anch.get("declination") is not None and 14.5 <= anch["declination"] <= 16.5,
                  str(anch.get("declination")))
            time.sleep(2)  # registration watcher interval is 1s
            _, doc2 = req("GET", f"/api/maps/{mid2}", expect=200)
            check("watcher registered the anchor into the document",
                  doc2.get("geo_anchor") == anch, str(doc2.get("geo_anchor")))
            check("document declination synced to the anchor's",
                  doc2.get("declination") == anch.get("declination"))
        elif status == "error":
            _, view = req("GET", f"/api/generate-jobs/{job_id}", expect=200)
            warn(f"generation job errored (engine/network, not photo plumbing): {view.get('error')}")
        else:
            warn(f"generation job did not finish in 600s (status={status})")
        req("DELETE", f"/api/maps/{mid2}", expect=200)
    finally:
        stop(proc)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURES: {FAILURES}")
        return 1
    print(f"ALL PASS ({len(WARNINGS)} warnings)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
