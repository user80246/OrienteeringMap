# Local edition v1.6 — end-to-end HTTP proof for station-1 in-editor
# base-map generation, run against an ASSEMBLED local package (the
# stage copy of the final zip), not the repo tree:
#
#   boot the package's own backend/run_local.py (port 25117)
#   -> cookie-less /auth/me auto-logs in as the demo account
#   -> GET /generate/available says the bundled engine is usable
#   -> create a map, POST /maps/{id}/generate-base for a 600 x 600 m
#      patch at Queen Elizabeth Park, Vancouver (HRDEM country)
#   -> a second POST while it runs is refused with 409
#   -> poll the job to done; the result carries a JPEG data-URL base
#      image plus machine-read settings (declination from the .omap
#      product, scale/interval from -mapqc.json)
#   -> GET the map: the watcher has registered the base image into
#      the stored document and synced scale / interval / declination
#   -> regression: the classic base-image upload endpoint still
#      accepts and clears an image on the same map.
#
# Run:
#   ORIMAP_PKG_DIR=~/workspace/.stage-v16/OrienteeringMap-Editor-Local-v1.6 \
#   ORIMAP_VENV_PY=~/workspace/tools/orimap-local-venv/bin/python \
#   python3 scripts/prove-generate.py
#
# The browser half (MapLibre extent box, panel clicks) cannot run on
# this machine (no headless browser); it is covered by the vitest SSR
# proofs in scripts/prove-base-gen.test.tsx. This script drives the
# exact endpoints those clicks call.

import http.cookiejar
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

PKG = os.path.expanduser(os.environ["ORIMAP_PKG_DIR"])
PY = os.path.expanduser(
    os.environ.get("ORIMAP_VENV_PY", "~/workspace/tools/orimap-local-venv/bin/python")
)
BASE = "http://127.0.0.1:25117"
FAILURES = []


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        FAILURES.append(label)


cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def req(method, path, body=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with opener.open(r, timeout=30) as resp:
            payload = json.loads(resp.read().decode() or "null")
            if expect is not None:
                check(f"{method} {path} -> {expect}", resp.status == expect, f"got {resp.status}")
            return resp.status, payload
    except urllib.error.HTTPError as e:
        payload = json.loads(e.read().decode() or "null")
        if expect is not None:
            check(f"{method} {path} -> {expect}", e.code == expect, f"got {e.code}: {payload}")
        return e.code, payload


def main():
    proc = subprocess.Popen(
        [PY, os.path.join(PKG, "backend", "run_local.py")],
        cwd=PKG, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        deadline = time.time() + 60
        up = False
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(BASE + "/", timeout=5) as resp:
                    up = resp.status == 200
                    if up:
                        break
            except Exception:
                time.sleep(1)
        check("package server boots and serves /", up)
        if not up:
            out = proc.stdout.read() if proc.stdout else ""
            print(out[-3000:])
            return 1

        _, me = req("GET", "/api/auth/me", expect=200)
        check("auto-login as demo with local_mode", me.get("local_mode") is True and me.get("email") == "demo@omap.cn")

        _, avail = req("GET", "/api/generate/available", expect=200)
        check("generator engine available", avail.get("available") is True, str(avail))

        _, m = req("POST", "/api/maps", {"name": "E2E 生成测试图", "scale": 10000}, expect=201)
        map_id = m["id"]
        check("test map created without base image", m.get("base_image") is None)

        body = {
            "lat": 49.2418, "lon": -123.1126, "scale": 10000, "interval": 5,
            "style": "forest", "extent_w": 600, "extent_h": 600,
        }
        _, started = req("POST", f"/api/maps/{map_id}/generate-base", body, expect=202)
        job_id = started["job_id"]
        check("generation job started", bool(job_id))

        req("POST", f"/api/maps/{map_id}/generate-base", body, expect=409)

        t0 = time.time()
        job = None
        while time.time() - t0 < 720:
            _, job = req("GET", f"/api/generate-jobs/{job_id}", expect=200)
            if job["status"] in ("done", "error"):
                break
            time.sleep(5)
        elapsed = time.time() - t0
        check("job reaches done", job and job["status"] == "done", f"status={job and job['status']} error={job and job.get('error')}")
        if not job or job["status"] != "done":
            print("log tail:", job and job.get("log_tail"))
            return 1
        print(f"INFO generation elapsed {elapsed:.0f}s, job elapsed_s={job['elapsed_s']}")
        result = job["result"]
        check("result base_image is a JPEG data URL", result["base_image"].startswith("data:image/jpeg;base64,") and len(result["base_image"]) > 100_000,
              f"len={len(result['base_image'])}")
        decl = result["declination"]
        check("declination synced from engine product (~+15.4 for Vancouver)", decl is not None and 14.5 < decl < 16.5, f"decl={decl}")
        check("scale/interval synced", result["scale"] == 10000 and result["interval"] == 5, str(result))

        # The lifespan watcher registers into the stored document.
        doc = None
        for _ in range(15):
            _, doc = req("GET", f"/api/maps/{map_id}", expect=200)
            if doc.get("base_image"):
                break
            time.sleep(1)
        check("stored doc has the generated base image", bool(doc and doc.get("base_image")))
        _, listing = req("GET", "/api/maps", expect=200)
        summary = next((x for x in listing if x["id"] == map_id), None)
        check("list summary has_base_image flag set", bool(summary and summary.get("has_base_image")))
        check("stored doc declination synced", doc and doc.get("declination") == decl, f"doc decl={doc and doc.get('declination')}")
        check("stored doc scale/interval synced", doc and doc.get("scale") == 10000 and doc.get("contour_interval") == 5)

        tiny = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
        _, up1 = req("PUT", f"/api/maps/{map_id}/base-image", {"base_image": tiny}, expect=200)
        check("classic upload endpoint still works", up1.get("base_image") == tiny)
        _, up2 = req("PUT", f"/api/maps/{map_id}/base-image", {"base_image": None}, expect=200)
        check("classic clear endpoint still works", up2.get("base_image") is None)

        req("DELETE", f"/api/maps/{map_id}", expect=200)
        return 1 if FAILURES else 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
