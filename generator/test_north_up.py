# -*- coding: utf-8 -*-
"""防回归测试：磁北按磁偏角建模（v6.18）+ 旋转不可复活（v6.17）。

背景两条定版：
- v6.17：用户图框旋转功能整体移除（旋转出图时北向线/北标曾
  与地形脱钩出错），--rotate 传入必须被忽略、产物不变。
- v6.18（外部评审第 3 条，Lijian 批准，2026-11-10）：磁北线
  必须按磁偏角计算，不能把图面竖直直接定义成磁北。实现：
  投影按 WMM2025 磁偏角 δ（图心 + 当天日期离线自动计算）
  校正全部地形——图面方位 = 真方位 − δ，磁北线画图面竖直，
  此时竖直即磁北，是算出来的、不是定义出来的。

本测试钉死四件事：
0. 磁偏角模型对权威值：温哥华/北京/伦敦三地与 NOAA 磁场
   计算器（WMM2025）口径误差 ≤0.5°（纯计算、离线、秒级）；
1. δ≠0（温哥华自动值约 +15°）时磁北线在图面上仍竖直（≤1°）；
2. δ≠0 时北标竖直（≤2°），且 Main Mall 图面方位 = 真方位
   − δ（±1.5°；几何经生产 Projector 投影——draw_map 逐点
   绘制 proj() 的输出，几何层断言即渲染方位断言）；
3. --rotate 仍被忽略：日志注明「旋转已取消」，且与不传时
   逐像素一致（同为 --declination 0 的两图全幅比对）。

跑法：python test_north_up.py（需联网拉 OSM/高程，约 8–12 分钟）
"""
import datetime
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import orienteering_map as om  # noqa: E402
PY = sys.executable
LAT, LON, SCALE = 49.2635, -123.2458, 4000
K = 300 / 25.4                      # 300 dpi：像素/毫米
ML, MT = 8.0, 18.0                  # 图面边距（左/上，mm）


def run_cli(extra, outdir, lat=LAT, lon=LON):
    cmd = [PY, str(HERE / "orienteering_map.py"),
           "--lat", str(lat), "--lon", str(lon),
           "--scale", str(SCALE), "--no-course",
           "--out", str(outdir)] + extra
    p = subprocess.run(cmd, capture_output=True, text=True,
                       cwd=str(HERE), timeout=900)
    assert p.returncode == 0, f"CLI 失败：{p.stdout}\n{p.stderr}"
    pngs = sorted(Path(outdir).glob("*.png"))
    assert pngs, "没有产出 PNG"
    return p.stdout, pngs[0]


def sheet_px(x_mm_from_center, y_mm_from_center, map_w_mm, map_h_mm):
    """图面坐标（以地图中心为原点、毫米、y 向上）→ 像素坐标。"""
    return ((ML + map_w_mm / 2 + x_mm_from_center) * K,
            (MT + map_h_mm / 2 - y_mm_from_center) * K)


def pca_angle_deg(pts):
    """点集主轴与图面竖直方向的夹角（度，0=竖直，折到 [0,90]）。"""
    c = pts - pts.mean(axis=0)
    _, _, vt = np.linalg.svd(c, full_matrices=False)
    vx, vy = vt[0]
    ang = abs(math.degrees(math.atan2(vx, -vy))) % 180.0
    return 180.0 - ang if ang > 90.0 else ang


RESULTS = HERE / "test-output" / "north-results.txt"


def log(msg):
    """结果同时打印并存档——长跑输出被截断时以存档为准。"""
    print(msg)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def parse_decl(cli_out):
    m = re.search(r"磁偏角：([+-]?\d+(?:\.\d+)?)°", cli_out)
    assert m, "CLI 日志里没有磁偏角行"
    return float(m.group(1))


def measure_north_lines(png_path, map_w_mm=208.0, half_w_m=416.0):
    """在海岸图幅上逐条量磁北线与图面竖直的夹角（方法沿用
    v6.17 教训：海色掩膜排陆上红系像素；逐条量、不用整片点云
    做主轴分析——斜岸线包络会把主轴拉偏，v6.17 实测假出 26°）。"""
    ic = np.asarray(Image.open(png_path).convert("RGB")).astype(np.float32)
    R, G, B = ic[:, :, 0], ic[:, :, 1], ic[:, :, 2]
    sea = (np.abs(R - 102) < 25) & (np.abs(G - 204) < 25) & \
          (np.abs(B - 245) < 25)
    sea_d = sea.copy()
    for _ in range(4):
        sea_d[1:, :] |= sea_d[:-1, :]
        sea_d[:-1, :] |= sea_d[1:, :]
        sea_d[:, 1:] |= sea_d[:, :-1]
        sea_d[:, :-1] |= sea_d[:, 1:]
    sea_red = (R - G > 35) & (R - B > 10)
    band = np.zeros_like(sea_red)
    band[:, :int((ML + 0.5 * map_w_mm) * K)] = True
    ys, xs = np.nonzero(sea_red & sea_d & band)
    assert len(xs) > 2000, f"北向线像素太少（{len(xs)}），测量不可靠"
    best = None
    for k in range(-4, 2):
        line_mm = (k * 100.0 + half_w_m) / (2 * half_w_m) * map_w_mm
        sel = np.abs(xs / K - ML - line_mm) <= 2.0
        if sel.sum() < 500:
            continue
        ang = pca_angle_deg(np.column_stack([xs[sel], ys[sel]]))
        if best is None or sel.sum() > best[1]:
            best = (ang, int(sel.sum()), line_mm)
    assert best is not None, "没找到可测量的北向线"
    return best


def main_mall_raw():
    """Main Mall 几何专查（out geom 自带坐标），返回原始经纬度
    序列。只查一次、同一份几何用两个投影器分别投影——两次查询
    可能拿到不同路段/不同节点序，混着比会假报警（v6.18 实测：
    abs() 吞掉有向方位的符号后，-28.4° 的线被读成 +43.8°，
    假出「方位 = 真方位 + δ」）。主抓取的大查询在 Overpass
    繁忙时会返回残缺结果（v6.17 实测），专查小而稳。"""
    import requests as _rq
    _q = ('[out:json][timeout:60];'
          'way["name"~"Main Mall"](49.2585,-123.2520,49.2685,-123.2395);'
          'out geom;')
    best = None
    for _attempt in range(3):
        try:
            _r = _rq.post("https://overpass-api.de/api/interpreter",
                          data={"data": _q},
                          headers={"User-Agent":
                                   "orienteering-map-maker/1.0"},
                          timeout=90)
            for e in _r.json().get("elements", []):
                geom = e.get("geometry") or []
                if len(geom) >= 2:
                    raw = [(g["lat"], g["lon"]) for g in geom]
                    p0 = om.Projector(LAT, LON)
                    a, b = p0(*raw[0]), p0(*raw[-1])
                    d = math.hypot(b[0] - a[0], b[1] - a[1])
                    if best is None or d > best[0]:
                        best = (d, raw)
        except Exception:
            pass
        if best:
            break
    assert best, "没找到 Main Mall 几何（专查三次均失败）"
    return best[1]


def line_orientation_deg(pts):
    """线状地物的无向方位（模 180°，0=南北向、90=东西向）。
    必须用无向方位比：节点序正反不定时有向方位差 180°，
    abs() 又吞符号，两者都会把 −δ 读成 +δ（v6.18 实测教训）。"""
    v = math.degrees(math.atan2(pts[-1][0] - pts[0][0],
                                pts[-1][1] - pts[0][1]))
    return v % 180.0


def main():
    import declination as dm
    if RESULTS.exists():
        RESULTS.unlink()

    # 0) 磁偏角模型对权威值（NOAA 磁场计算器 WMM2025 口径，
    #    2026 年末公开值；长期变化约 0.1°/年，±0.5° 容差可
    #    覆盖 2026–2028，WMM 2030 换代时更新这组常数）
    for name, la, lo, ref in [("温哥华", 49.2635, -123.2458, 15.4),
                              ("北京", 40.0135, 116.3890, -7.6),
                              ("伦敦", 51.5074, -0.1278, 1.2)]:
        v = dm.magnetic_declination(la, lo)
        assert abs(v - ref) <= 0.5, \
            f"{name}磁偏角 {v:+.2f}° 与权威值 {ref:+.1f}° 差超 0.5°"
        log(f"[0] {name}磁偏角 {v:+.2f}°（权威值 {ref:+.1f}°，"
            f"差 {abs(v - ref):.2f}° ≤0.5°）✓")

    out_a = HERE / "test-output" / "north-a"
    out_b = HERE / "test-output" / "north-b"
    out_c = HERE / "test-output" / "north-c"
    out_d = HERE / "test-output" / "north-d"
    _, png_a = run_cli(["--declination", "0"], out_a)
    log_b, png_b = run_cli(["--declination", "0", "--rotate", "-28"],
                           out_b)
    out_c_log, png_c = run_cli([], out_c)
    decl_used = parse_decl(out_c_log)
    decl_model = dm.magnetic_declination(LAT, LON)
    assert abs(decl_used - decl_model) <= 0.15, \
        f"CLI 用的磁偏角 {decl_used} 与模型值 {decl_model:.2f} 不符"
    assert decl_used >= 13.0, \
        f"温哥华自动磁偏角异常：{decl_used}（应约 +15°）"
    log(f"[*] 温哥华自动磁偏角 δ={decl_used:+.1f}°"
        f"（模型 {decl_model:+.2f}°）")

    # 3) --rotate 必须被忽略且有日志注明，产物逐像素一致
    assert "旋转已取消" in log_b, "传入 --rotate 时日志未注明旋转已取消"
    ia = np.asarray(Image.open(png_a).convert("RGB"), dtype=np.int16)
    ib = np.asarray(Image.open(png_b).convert("RGB"), dtype=np.int16)
    assert ia.shape == ib.shape, "两次出图尺寸不一致"
    diff = np.abs(ia - ib).max(axis=2) > 8
    frac = diff.mean()
    assert frac < 0.001, f"传入 --rotate 后产物被改变（差异像素 {frac:.2%}）"
    log(f"[3] --rotate 被忽略：日志已注明，产物差异像素 {frac:.3%} ✓")

    # 1) δ≠0 时磁北线仍竖直（海岸图幅，自动磁偏角）
    _, png_d = run_cli([], out_d, lat=49.2700, lon=-123.2580)
    ang_line, n_line, line_mm = measure_north_lines(png_d)
    assert ang_line <= 1.0, f"δ≠0 时磁北线不竖直：偏 {ang_line:.2f}°"
    log(f"[1] δ={decl_used:+.1f}° 时磁北线（图面 {line_mm:.0f}mm 处，"
        f"{n_line} 像素）与图面竖直夹角 {ang_line:.2f}°（≤1°）✓")

    # 2a) δ≠0 时北标竖直（右上角窗口：纯红 ∪ 中灰飞镖像素主轴）。
    # 窗口必须贴着飞镖本体（±7.2mm × ±6mm）：窗口放大时，旋转
    # 后的地形浅灰像素会混进灰掩膜把主轴拉偏（实测伪出 10°，
    # 而飞镖目检笔直、收紧窗口后 1.03°）——同 [1] 的包络教训。
    img = np.asarray(Image.open(png_c).convert("RGB")).astype(np.float32)
    map_w_mm, map_h_mm = 208.0, 180.0
    R, G, B = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    cx, cy = sheet_px(208 / 2 - 9, 180 / 2 - 10, map_w_mm, map_h_mm)
    win = np.zeros_like(R, dtype=bool)
    win[int(cy - 7.2 * K):int(cy + 7.2 * K),
        int(cx - 6 * K):int(cx + 6 * K)] = True
    red = (R > 200) & (G < 80) & (B < 80)
    grey = (np.abs(R - G) < 12) & (np.abs(G - B) < 12) & (R > 165) & (R < 230)
    ys, xs = np.nonzero((red | grey) & win)
    assert len(xs) > 300, f"北标像素太少（{len(xs)}），测量不可靠"
    ang_emb = pca_angle_deg(np.column_stack([xs, ys]))
    assert ang_emb <= 2.0, f"δ≠0 时北标不竖直：偏 {ang_emb:.2f}°"
    log(f"[2a] δ={decl_used:+.1f}° 时北标轴线偏竖直 {ang_emb:.2f}°"
        f"（≤2°），与磁北线同向 ✓")

    # 2b) Main Mall 图面方位 = 真方位 − δ（无向方位、模 180°
    #     比对；同一份原始几何、两个投影器各投一次）
    raw = main_mall_raw()
    true_b = line_orientation_deg(
        [om.Projector(LAT, LON)(*r) for r in raw])
    # Main Mall 是 NW–SE 走向：无向方位约 151.6°（v6.17 用
    # abs() 读出的 28.4° 是同一条线的折叠值）
    assert 140 <= true_b <= 165, \
        f"Main Mall 真方位角异常：{true_b:.1f}°"
    paper_b = line_orientation_deg(
        [om.Projector(LAT, LON, decl_deg=decl_used)(*r) for r in raw])
    expect = (true_b - decl_used) % 180.0
    d_ang = min(abs(paper_b - expect), 180.0 - abs(paper_b - expect))
    assert d_ang <= 1.5, \
        f"Main Mall 图面方位 {paper_b:.1f}° ≠ 真方位 {true_b:.1f}° " \
        f"− δ {decl_used:.1f}° = {expect:.1f}°（差 {d_ang:.2f}°）"
    log(f"[2b] Main Mall 真方位 {true_b:.1f}°，图面方位 "
        f"{paper_b:.1f}° = 真方位 − δ（{expect:.1f}°，差 "
        f"{d_ang:.2f}° ≤1.5°）✓")

    log("test_north_up 全部通过：磁北按磁偏角建模，旋转不可复活。")


if __name__ == "__main__":
    main()
