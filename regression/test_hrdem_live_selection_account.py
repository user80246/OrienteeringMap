# -*- coding: utf-8 -*-
"""HRDEM 实时选景确定性与消费栅格入账回归（2026-12-25）。

守的错误类：无基线钉扎时 HRDEM 走「STAC 首个命中」（顺序由
服务端决定、dtm/dsm 可能异景），且选景/资产/消费栅格都不
入账——跨日数字漂移（UBC 真绿 14,762.5→12,733.8）无从
归因。通用规则：实时查询与建基线同走确定性选景规则
_hrdem_select（完整覆盖∧dtm+dsm 同景，datetime 降序、
id 升序）；同一图框一进程只查一次；选景登记 _HRDEM_LIVE
随 run.json 落盘；消费栅格哈希常开入账（不依赖 AUDIT
env）；无完整覆盖景落旧首个命中时必须公告。

离线：桩替 _hrdem_select/_hrdem_baseline_load，不联网。
用法（包根目录）：python regression/test_hrdem_live_selection_account.py
退出码 0 全过、1 有失败。
"""
import contextlib
import io
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
for k in list(os.environ):
    if k.startswith("ORIMAP_HRDEM"):
        del os.environ[k]

import orienteering_map as om  # noqa: E402

_ORIG_BASELINE_LOAD = om._hrdem_baseline_load

FAILS = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def reset():
    for k in list(os.environ):
        if k.startswith("ORIMAP_HRDEM"):
            del os.environ[k]
    om._HRDEM_LIVE.update(cache_key=None, assets=None,
                          selection=None, announced=False,
                          source=None)
    om._HRDEM_BL.update(manifest=None, roles={}, consumed={},
                        manifest_path=None, disabled=False,
                        auto={})
    om._HRDEM_AUDIT["entries"].clear()
    om._hrdem_baseline_load = lambda: None


PROJ = om.Projector(49.2613, -123.2501, 15.358276759467508)
REC = {"rule": "test-rule",
       "chosen": {"id": "2_3-mosaic-1m",
                  "datetime": "2023-08-13T12:00:00Z"},
       "candidates": [{"id": "2_3-mosaic-1m"}]}
ASSETS = {"dtm": "https://example.invalid/x-dtm.tif",
          "dsm": "https://example.invalid/x-dsm.tif"}

# 1) 确定性选景被采用、登记、宣布未钉扎；同图框第二次不重查
reset()
calls = []


def fake_select(proj, hw, hh):
    calls.append(1)
    return dict(ASSETS), dict(REC)


om._hrdem_select = fake_select
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    a1 = om._hrdem_assets(PROJ, 280.0, 210.0)
    a2 = om._hrdem_assets(PROJ, 280.0, 210.0)
check("select-assets", a1 == ASSETS and a2 == ASSETS)
check("select-once-per-frame", len(calls) == 1, f"calls={len(calls)}")
check("selection-registered",
      (om._HRDEM_LIVE.get("selection") or {}).get(
          "chosen", {}).get("id") == "2_3-mosaic-1m")
check("unpinned-announced", "未钉扎" in buf.getvalue())
check("live-source-not-pinned",
      om._HRDEM_LIVE.get("source") == "live_select"
      and om._hrdem_pinned_actual() is False)

# 2) 无完整覆盖景 -> 落旧首个命中必须公告（桩替 requests）
reset()
om._hrdem_select = lambda proj, hw, hh: (None, {"candidates": []})


class _Resp:
    def raise_for_status(self):
        pass

    def json(self):
        return {"features": [
            {"assets": {"dtm": {"href": ASSETS["dtm"]}}},
            {"assets": {"dsm": {"href": ASSETS["dsm"]}}}]}


_orig_get = om.requests.get
om.requests.get = lambda *a, **kw: _Resp()
try:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        a3 = om._hrdem_assets(PROJ, 280.0, 210.0)
finally:
    om.requests.get = _orig_get
check("fallback-assets", a3 == ASSETS)
check("fallback-announced", "首个命中" in buf.getvalue())
check("fallback-registered",
      (om._HRDEM_LIVE.get("selection") or {}).get(
          "rule") == "fallback_first_hit")
check("fallback-source-not-pinned",
      om._HRDEM_LIVE.get("source") == "fallback_first_hit"
      and om._hrdem_pinned_actual() is False)

# 3) 消费栅格常开入账（无 AUDIT env）；同规格异栅格哈希可分辨
reset()
xs = np.linspace(-280, 280, 63)
ys = np.linspace(-210, 210, 47)
g1 = np.zeros((47, 63))
g2 = g1.copy()
g2[20, 34] += 2.8          # UBC 一案 DSM 翻像元量级
e1 = om._hrdem_record("dsm", xs, ys, g1)
check("audit-always-on",
      om._HRDEM_AUDIT["entries"].get(e1["key"]) is e1)
e2 = om._hrdem_record("dsm", xs, ys, g2)
check("same-key-diff-hash",
      e1["key"] == e2["key"]
      and e1["grid_sha256"] != e2["grid_sha256"])

# 4) 基线成功采用 -> pinned True（实际来源 baseline）
reset()
_real_load = _ORIG_BASELINE_LOAD
import hashlib as _hl
import json as _json
import tempfile as _tf
_tmp = _tf.mkdtemp(prefix="hrdem-bl-")
_clip = os.path.join(_tmp, "clip-dtm.tif")
with open(_clip, "wb") as _f:
    _f.write(b"fake-clip")
_man = {"baseline_id": "test-bl",
        "source": {"item_id": "test-item"},
        "assets": {"dtm": {
            "clip_file": "clip-dtm.tif",
            "clip_sha256": _hl.sha256(b"fake-clip").hexdigest()}},
        "consumed_grids": []}
_man_path = os.path.join(_tmp, "manifest.json")
with open(_man_path, "w", encoding="utf-8") as _f:
    _json.dump(_man, _f)
os.environ["ORIMAP_HRDEM_BASELINE"] = _man_path
os.environ["ORIMAP_HRDEM_BASELINE_AUTO"] = "1"
om._hrdem_baseline_load = _real_load
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    a4 = om._hrdem_assets(PROJ, 280.0, 210.0)
check("baseline-assets", a4 == {"dtm": _clip}, f"a4={a4}")
check("baseline-source-pinned",
      om._HRDEM_LIVE.get("source") == "baseline"
      and om._hrdem_pinned_actual() is True)

# 5) 设基线变量但加载失败转实时 -> 不得误记 pinned
#    （GPT 复审 2026-12-26 登记语义漏洞）
reset()
os.environ["ORIMAP_HRDEM_BASELINE"] = os.path.join(
    _tmp, "missing-manifest.json")
os.environ["ORIMAP_HRDEM_BASELINE_AUTO"] = "1"
om._hrdem_baseline_load = _real_load
om._hrdem_select = fake_select
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    a5 = om._hrdem_assets(PROJ, 280.0, 210.0)
check("baseline-fail-falls-to-live", a5 == ASSETS)
check("baseline-fail-not-pinned",
      om._HRDEM_LIVE.get("source") == "live_select"
      and om._hrdem_pinned_actual() is False,
      f"source={om._HRDEM_LIVE.get('source')}")

print(f"{'ALL PASS' if not FAILS else 'FAIL: ' + ','.join(FAILS)}")
sys.exit(1 if FAILS else 0)
