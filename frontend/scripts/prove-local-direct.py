# Local edition v1.3 — HTTP proof for the backend half of direct entry.
#
# Boots the REAL server twice and drives it over HTTP:
#   1. Local mode (ORIMAP_LOCAL=1, scratch data dir): a brand-new
#      client with NO cookies must get a signed-in /auth/me
#      (local_mode: true, demo account, om_session cookie issued),
#      the seeded sample map must be listed, and map CRUD must not
#      regress. A second cookie-less client must auto-login again.
#   2. Online mode (no ORIMAP_LOCAL, dummy MONGO_URL): the same
#      cookie-less requests must stay 401 — the auto-login branch is
#      gated on LOCAL_MODE and the online gate is untouched. (The
#      401s are raised before any DB access, so no Mongo server is
#      needed for this proof.)
#
# Run:
#   ORIMAP_VENV_PY=~/workspace/tools/orimap-local-venv/bin/python \
#   ORIMAP_ONLINE_VENV_PY=/tmp/orimap-online-venv/bin/python \
#   python3 scripts/prove-local-direct.py
# Requires frontend/dist to exist (npm run build) for the SPA checks.

import http.cookiejar
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, "..", "..", "backend"))
FRONTEND_DIST = os.path.normpath(os.path.join(HERE, "..", "dist"))
LOCAL_PY = os.path.expanduser(os.environ.get("ORIMAP_VENV_PY", "~/workspace/tools/orimap-local-venv/bin/python"))
ONLINE_PY = os.path.expanduser(os.environ.get("ORIMAP_ONLINE_VENV_PY", "/tmp/orimap-online-venv/bin/python"))
LOCAL_PORT = 25198
ONLINE_PORT = 25199

FAILURES = []


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        FAILURES.append(label)


def boot(py, port, env_extra, cwd=BACKEND):
    env = dict(os.environ)
    env.pop("ORIMAP_LOCAL", None)
    env.pop("ORIMAP_DATA_DIR", None)
    env.update(env_extra)
    proc = subprocess.Popen(
        [py, "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 40
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError(f"server exited early on port {port}:\n{out[-3000:]}")
        try:
            with urllib.request.urlopen(base + "/api/", timeout=2) as r:
                if r.status == 200:
                    return proc, base
        except Exception:
            time.sleep(0.4)
    proc.kill()
    raise RuntimeError(f"server on port {port} did not come up")


class Client:
    """One simulated browser: its own cookie jar."""

    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req, timeout=10) as r:
                raw = r.read().decode()
                return r.status, (json.loads(raw) if raw and "json" in r.headers.get("Content-Type", "") else raw), r.headers
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = raw
            return e.code, parsed, e.headers

    def has_cookie(self, name):
        return any(c.name == name for c in self.jar)


def local_mode_proof():
    print("== local mode (ORIMAP_LOCAL=1, fresh data dir) ==")
    data_dir = tempfile.mkdtemp(prefix="orimap-v13-local-")
    proc, base = boot(LOCAL_PY, LOCAL_PORT, {
        "ORIMAP_LOCAL": "1", "ORIMAP_DATA_DIR": data_dir,
        "ORIMAP_FRONTEND_DIST": FRONTEND_DIST,
    })
    try:
        fresh = Client(base)  # brand-new browser: no cookies at all
        status, me, headers = fresh.call("GET", "/api/auth/me")
        check("no-cookie GET /auth/me -> 200 (auto-login)", status == 200, f"got {status}")
        check("me.local_mode is true", isinstance(me, dict) and me.get("local_mode") is True, str(me))
        check("me is the seeded demo account", isinstance(me, dict) and me.get("email") == "demo@omap.cn", str(me))
        check("Set-Cookie issued om_session", "om_session" in (headers.get("Set-Cookie") or ""))
        check("cookie jar holds om_session", fresh.has_cookie("om_session"))

        status, maps, _ = fresh.call("GET", "/api/maps")
        check("GET /maps -> 200 with the seeded sample", status == 200 and len(maps) == 1, f"{status} {maps if status != 200 else len(maps)}")
        sample = maps[0]
        check("sample map is the seed （示例）", "示例" in sample.get("name", ""), sample.get("name", ""))
        check("sample carries 28 features / 7 controls",
              len(sample.get("features", [])) == 28 and len(sample.get("controls", [])) == 7,
              f"{len(sample.get('features', []))}/{len(sample.get('controls', []))}")

        status, created, _ = fresh.call("POST", "/api/maps", {
            "name": "v1.3直达测试图", "scale": 10000, "width": 1050, "height": 1485,
        })
        check("POST /maps -> 201", status == 201, f"got {status}")
        mid = created["id"]
        status, doc, _ = fresh.call("GET", f"/api/maps/{mid}")
        check("GET created map -> 200, name roundtrips", status == 200 and doc.get("name") == "v1.3直达测试图")
        put_body = {k: doc[k] for k in (
            "name", "description", "scale", "width", "height", "contour_interval",
            "declination", "versions", "base_opacity", "base_visible",
            "base_transform", "layout", "whiteout_strokes", "features", "controls")}
        put_body["name"] = "v1.3直达测试图·改"
        status, updated, _ = fresh.call("PUT", f"/api/maps/{mid}", put_body)
        check("PUT /maps -> 200, rename roundtrips", status == 200 and updated.get("name") == "v1.3直达测试图·改", f"{status}")

        second = Client(base)  # another brand-new browser
        status, me2, _ = second.call("GET", "/api/auth/me")
        check("second no-cookie client auto-logs in too", status == 200 and me2.get("local_mode") is True)
        status, maps2, _ = second.call("GET", "/api/maps")
        check("second client sees both maps", status == 200 and len(maps2) == 2, f"{status} {len(maps2) if status == 200 else ''}")
        check("most recently updated map sorts first", maps2[0]["id"] == mid)

        status, _, _ = fresh.call("POST", "/api/auth/login", {"email": "demo@omap.cn", "password": "wrong"})
        check("wrong-password login still -> 401", status == 401, f"got {status}")
        status, who, _ = fresh.call("POST", "/api/auth/login", {"email": "demo@omap.cn", "password": "demo1234"})
        check("real demo login still -> 200", status == 200 and who.get("email") == "demo@omap.cn")

        status, _, _ = fresh.call("DELETE", f"/api/maps/{mid}")
        check("DELETE /maps -> 200", status == 200, f"got {status}")
        status, _, _ = fresh.call("GET", f"/api/maps/{mid}")
        check("deleted map -> 404", status == 404, f"got {status}")

        status, root, _ = fresh.call("GET", "/")
        check("GET / serves the SPA", status == 200 and "<html" in str(root).lower())
        status, deep, _ = fresh.call("GET", f"/maps/{sample['id']}")
        check("GET /maps/<id> deep link serves the SPA (editor route)", status == 200 and "<html" in str(deep).lower())

        fresh.call("POST", "/api/auth/logout")
        status, me3, _ = fresh.call("GET", "/api/auth/me")
        check("local logout bounces back via auto-login (by design)", status == 200 and me3.get("local_mode") is True)
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def online_mode_proof():
    print("== online mode (no ORIMAP_LOCAL, dummy MONGO_URL) ==")
    if not os.path.exists(ONLINE_PY):
        check("online test venv present", False, f"{ONLINE_PY} missing — create it with motor+pymongo installed")
        return
    proc, base = boot(ONLINE_PY, ONLINE_PORT, {
        "MONGO_URL": "mongodb://127.0.0.1:9/orimap?serverSelectionTimeoutMS=500",
        "DB_NAME": "orimap_proof",
    })
    try:
        anon = Client(base)
        status, body, _ = anon.call("GET", "/api/auth/me")
        check("online no-cookie GET /auth/me -> 401 (gate unchanged)", status == 401, f"got {status}: {body}")
        check("online 401 carries no local_mode grant", not (isinstance(body, dict) and body.get("local_mode")))
        status, _, _ = anon.call("GET", "/api/maps")
        check("online no-cookie GET /api/maps -> 401", status == 401, f"got {status}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def main():
    if not os.path.isdir(FRONTEND_DIST):
        print(f"frontend/dist missing at {FRONTEND_DIST} — run npm run build first")
        return 1
    local_mode_proof()
    online_mode_proof()
    print(f"\n{'ALL PASS' if not FAILURES else 'FAILURES: ' + str(FAILURES)}")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
