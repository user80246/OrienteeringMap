# -*- coding: utf-8 -*-
"""decl_lock 登记语义回归（2026-12-25 QE 核查）。

守的错误类：run.json 无条件登记 decl_lock（随包基线钉版值），
却不标本次是否采用——新图实际用当日 WMM 值时，钉版值与顶层
decl_deg 并列成假矛盾（QE：钉版 15.3414055°/2026-11-30 登记
帧 1100×860 vs 采用 15.3327054°/2026-12-24 现算、832×720
新图）；且 WMM 计算日未登记，跨午夜长跑 run_date（写盘日）
比计算日晚一天、无法复算采用值。

通用规则：偏角一次解析（_resolve_declination）同时产出采用
值/来源/来源日期/钉版是否采用及原因；run.json 登记
decl_date＋decl_lock.applied/reason。判定行为与 v6.66 item9
软/严分流一致，本测试同时钉住五条判定分支不漂移。

离线：不读基线文件、不联网（WMM 用 declination.py 离线模型
复算 QE 两值逐字对账）。用法（包根目录）：
    python regression/test_decl_lock_record.py
退出码 0 全过、1 有失败。
"""
import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import declination as dm  # noqa: E402
import orienteering_map as om  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


# QE 登记帧钉版（补充清单 qe-hrdem-baseline-v1-supplement v1，
# 制图日期 2026-11-30，帧心 49.24211,-123.1124，1100×860）
LOCK = (15.341405523385944, {
    "decl_deg": 15.341405523385944,
    "frame": {"lat": 49.24211, "lon": -123.1124,
              "extent_w": 1100.0, "extent_h": 860.0,
              "decl_deg": 15.341405523385944},
    "supplement_id": "qe-hrdem-baseline-v1-supplement",
    "supplement_version": 1,
    "effective_date": "2026-11-30", "model": "WMM2025"})
D24 = datetime.date(2026, 12, 24)

# 0 两值复算对账：钉版＝帧心 2026-11-30 WMM；QE 采用值＝
#   图心 49.2421 在 2026-12-24 的 WMM（run_date 写盘日
#   2026-12-25 的值不同，这正是 decl_date 要登记的原因）
check("lock value = WMM(frame centre, 2026-11-30)",
      dm.magnetic_declination(49.24211, -123.1124,
                              datetime.date(2026, 11, 30))
      == LOCK[0])
check("QE adopted = WMM(49.2421, 2026-12-24) verbatim",
      dm.magnetic_declination(49.2421, -123.1124, D24)
      == 15.332705354000364)
check("write-day value differs (decl_date is load-bearing)",
      dm.magnetic_declination(49.2421, -123.1124,
                              datetime.date(2026, 12, 25))
      != 15.332705354000364)

# 1 QE 本案：普通生成＋不同图（832×720、图心差 1e-5°）→
#   钉版不采用、当日 WMM、登记 applied=False＋原因＋日期
r = om._resolve_declination(LOCK, False, None, 49.2421,
                            -123.1124, 416.0, 360.0, today=D24)
check("QE new map: lock not applied",
      r["lock_applied"] is False
      and r["lock_reason"] == "different_frame_new_map"
      and r["same_frame"] is False, str(r))
check("QE new map: decl = WMM today, decl_date = today",
      r["decl"] == 15.332705354000364
      and r["decl_date"] == "2026-12-24"
      and r["decl_src"] == "WMM2025 自动计算")
rec = om._decl_lock_record(LOCK, r)
check("run.json record self-describing when not applied",
      rec["applied"] is False
      and rec["reason"] == "different_frame_new_map"
      and rec["decl_deg"] == LOCK[0]
      and rec["effective_date"] == "2026-11-30")
check("record does not mutate supplement info",
      "applied" not in LOCK[1] and "reason" not in LOCK[1])

# 2 普通生成＋同一张图 → 钉版原样复现，decl_date＝制图日期
r = om._resolve_declination(LOCK, False, None, 49.24211,
                            -123.1124, 550.0, 430.0, today=D24)
check("same frame: lock applied verbatim",
      r["lock_applied"] is True
      and r["lock_reason"] == "same_frame"
      and r["decl"] == LOCK[0]
      and r["decl_date"] == "2026-11-30", str(r))
check("same frame record applied",
      om._decl_lock_record(LOCK, r)["applied"] is True)

# 3 严格锁定：不同图也采用钉版；手动冲突值抛错（main 转停机）；
#   手动同值不冲突
r = om._resolve_declination(LOCK, True, None, 49.2421,
                            -123.1124, 416.0, 360.0, today=D24)
check("strict: lock applied regardless of frame",
      r["lock_applied"] is True
      and r["lock_reason"] == "strict_lock"
      and r["decl"] == LOCK[0])
try:
    om._resolve_declination(LOCK, True, 15.0, 49.24211,
                            -123.1124, 550.0, 430.0, today=D24)
    check("strict manual conflict raises", False, "no raise")
except ValueError as e:
    check("strict manual conflict raises", "磁偏角冲突" in str(e))
r = om._resolve_declination(LOCK, True, LOCK[0], 49.24211,
                            -123.1124, 550.0, 430.0, today=D24)
check("strict manual == lock passes", r["decl"] == LOCK[0])

# 4 普通生成＋手动值 → 手动为准，decl_date=None（不冒充当日）
r = om._resolve_declination(LOCK, False, 14.5, 49.24211,
                            -123.1124, 550.0, 430.0, today=D24)
check("manual override: lock unused, no date claimed",
      r["lock_applied"] is False
      and r["lock_reason"] == "manual_override"
      and r["decl"] == 14.5 and r["decl_date"] is None)

# 5 无钉版在场：WMM 现算＋日期，decl_lock 登记为 None
r = om._resolve_declination(None, False, None, 49.2421,
                            -123.1124, 416.0, 360.0, today=D24)
check("no lock: WMM + date, record None",
      r["lock_reason"] == "no_lock"
      and r["decl"] == 15.332705354000364
      and r["decl_date"] == "2026-12-24"
      and om._decl_lock_record(None, r) is None)

# 6 登记帧信息残缺（无 frame）不得误判同图
bad = (LOCK[0], {"decl_deg": LOCK[0],
                 "effective_date": "2026-11-30"})
r = om._resolve_declination(bad, False, None, 49.24211,
                            -123.1124, 550.0, 430.0, today=D24)
check("missing frame never same_frame",
      r["same_frame"] is False and r["lock_applied"] is False)

print(f"\n{'ALL PASS' if not FAILS else 'FAILURES: ' + str(FAILS)}")
sys.exit(1 if FAILS else 0)
