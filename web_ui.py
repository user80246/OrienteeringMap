#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
定向越野地图生成器 · 本地网页界面 v6.70
布局：左侧 MapLibre 互动地图（选制图范围），右侧参数面板。
运行：python web_ui.py  然后浏览器打开 http://127.0.0.1:18765
只监听本机，不对外开放。地图瓦片与数据均为全球服务，本软件全球可用。
"""
import json
import mimetypes
import re
import subprocess
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from version import ENGINE_VERSION

BASE = Path(__file__).resolve().parent
PORT = 32917

# v6.61：启动依赖预检（2026-12-09 用户报生成失败 ModuleNotFoundError:
# No module named 'scipy'）。根因：start_webui.bat 的门禁只查 5 个库
# （matplotlib/shapely/requests/pyproj/rasterio），缺 scipy 的机器照常
# 开界面，点生成才在引擎子进程里中途崩溃。本版三道防线：① start_webui.bat
# 改查 requirements.txt 全部 8 个库，缺了自动补装；② 本文件启动时自查，
# 缺关键依赖时页面顶部显示中文提示；③ 点生成先过门禁，缺关键依赖直接
# 返回中文提示，不启动引擎子进程；引擎万一仍报 ModuleNotFoundError 也
# 改写为同一提示，永不抛原始 traceback。scipy 仍为硬依赖（本版不改），
# 见 RESIDUALS-v6.61.md。
REQUIRED_DEPS = ("numpy", "scipy", "matplotlib", "shapely", "pyproj",
                 "rasterio", "requests")
# laspy：只在用户自备 LAS/LAZ 目录（ORIMAP_LIDAR_DIR）现算低带格时才
# import（lidar_lowband._grid_from_las）；正常出图走随包 npz，不阻塞
# 生成，故列为非关键，但仍在 start_webui.bat 门禁内补装。
OPTIONAL_DEPS = ("laspy",)
DEP_FIX_HINT = ("修复办法：关掉本窗口，用 start_webui.bat 重新启动"
                "（会自动补装缺失的组件）；或在命令行运行 "
                "pip install -r requirements.txt（需联网；Windows 上 "
                "scipy 用官方 wheel 安装）")


def _probe_deps():
    missing, opt_missing = [], []
    for _name in REQUIRED_DEPS:
        try:
            __import__(_name)
        except ImportError:
            missing.append(_name)
    for _name in OPTIONAL_DEPS:
        try:
            __import__(_name)
        except ImportError:
            opt_missing.append(_name)
    return missing, opt_missing


DEP_MISSING, DEP_OPTIONAL_MISSING = _probe_deps()


def _missing_deps_message(names):
    return (f"生成无法开始：本机缺少必需组件 {'、'.join(names)}。"
            f"{DEP_FIX_HINT}。")


def _dep_banner_html():
    if not DEP_MISSING and not DEP_OPTIONAL_MISSING:
        return ""
    _parts = []
    if DEP_MISSING:
        _parts.append(f"⚠️ 本机缺少生成必需的组件：<b>{'、'.join(DEP_MISSING)}</b>，"
                      f"现在点「生成地图」会直接失败。{DEP_FIX_HINT}。")
    if DEP_OPTIONAL_MISSING:
        _parts.append(f"提示：可选组件 {'、'.join(DEP_OPTIONAL_MISSING)} 未安装——"
                      f"只影响自备 LAS/LAZ 点云目录的现算，正常出图不受影响；"
                      f"需要时同样用上面的办法补装。")
    _body = "<br>".join(_parts)
    return ('<div style="background:#fdecea;color:#7a1f1a;border:1px solid '
            '#e0a49e;border-radius:8px;padding:10px 12px;font-size:13px;'
            f'margin-bottom:14px">{_body}</div>')


def _page_html():
    return PAGE.replace("<!--DEP-BANNER-->", _dep_banner_html())

PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>定向越野地图生成器 __ENGINE_VERSION__</title>
<link href="/static/maplibre-gl.css" rel="stylesheet">
<style>
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body { margin: 0; font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
         background: #f4f6f1; color: #21301c; display: flex; flex-direction: column; }
  header { background: #2e5d33; color: #fff; padding: 10px 16px;
           display: flex; align-items: baseline; gap: 14px; flex: 0 0 auto; }
  header h1 { margin: 0; font-size: 19px; }
  header p { margin: 0; opacity: .85; font-size: 12.5px; }
  main { flex: 1 1 auto; display: flex; min-height: 0; }
  #mapWrap { position: relative; flex: 1 1 auto; min-width: 0; }
  #map { position: absolute; inset: 0; }
  #searchBar { position: absolute; top: 12px; left: 12px; z-index: 5;
               display: flex; gap: 6px; width: min(430px, 70%); }
  #searchBar input { flex: 1; padding: 9px 11px; font-size: 14.5px; border: 0;
                     border-radius: 8px; box-shadow: 0 1px 5px rgba(0,0,0,.3); }
  #searchBar button { padding: 9px 16px; font-size: 14.5px; border: 0; cursor: pointer;
                      border-radius: 8px; background: #21301c; color: #fff;
                      box-shadow: 0 1px 5px rgba(0,0,0,.3); }
  #cross { position: absolute; left: 50%; top: 50%; z-index: 4; width: 22px; height: 22px;
           transform: translate(-50%, -50%); pointer-events: none; opacity: .75; }
  #cross::before, #cross::after { content: ""; position: absolute; background: #b400b4; }
  #cross::before { left: 50%; top: 0; width: 2px; height: 100%; transform: translateX(-50%); }
  #cross::after { top: 50%; left: 0; height: 2px; width: 100%; transform: translateY(-50%); }
  #extentInfo { position: absolute; left: 12px; bottom: 12px; z-index: 5;
                background: rgba(255,255,255,.92); border-radius: 8px;
                padding: 8px 11px; font-size: 12.5px; line-height: 1.55;
                box-shadow: 0 1px 5px rgba(0,0,0,.25); }
  aside { flex: 0 0 348px; overflow-y: auto; padding: 14px 14px 20px;
          background: #eef2e9; border-left: 1px solid #d5ddcd; }
  .card { background: #fff; border-radius: 12px; padding: 14px;
          box-shadow: 0 1px 4px rgba(0,0,0,.08); margin-bottom: 14px; }
  .card h2 { margin: 0 0 6px; font-size: 15px; color: #2e5d33; }
  label { display: block; font-size: 12.5px; color: #51604c; margin: 9px 0 3px; }
  input, select { width: 100%; padding: 8px 9px; font-size: 14.5px;
                  border: 1px solid #c9d2c4; border-radius: 8px; }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  #go { margin-top: 14px; width: 100%; padding: 12px; font-size: 16px;
        background: #2e5d33; color: #fff; border: 0; border-radius: 9px; cursor: pointer; }
  #go:disabled { background: #9db3a0; cursor: wait; }
  #fitBtn { margin-top: 8px; width: 100%; padding: 8px; font-size: 13.5px;
            background: #fff; color: #2e5d33; border: 1px solid #b9cdb2;
            border-radius: 8px; cursor: pointer; }
  #status { font-size: 13.5px; color: #51604c; min-height: 19px; margin-top: 9px; }
  #result img { width: 100%; border: 1px solid #d8ded2; border-radius: 8px; }
  .dl { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
  .dl a { flex: 1; text-align: center; padding: 9px 4px; border-radius: 8px;
          background: #eef3ea; color: #2e5d33; text-decoration: none;
          font-size: 13.5px; border: 1px solid #cfe0c8; white-space: nowrap; }
  .hint { font-size: 12px; color: #7a8774; line-height: 1.5; }
  #discNote { font-size: 12.5px; color: #2e5d33; background: #eef3ea;
              border-radius: 7px; padding: 7px 9px; margin: 8px 0 0;
              display: none; line-height: 1.55; }
  .modeRow { display: flex; gap: 16px; margin-top: 6px; font-size: 14px; }
  .modeRow label { display: flex; align-items: center; gap: 5px; margin: 0;
                   font-size: 14px; color: #21301c; }
  .modeRow input { width: auto; }
  #customBox { display: block; margin-top: 8px; }
  #customBox .btns { display: flex; gap: 8px; margin-top: 6px; }
  #customBox button { flex: 1; padding: 7px; font-size: 13px; background: #fff;
                      color: #2e5d33; border: 1px solid #b9cdb2;
                      border-radius: 7px; cursor: pointer; }
  .corner { width: 15px; height: 15px; background: #fff; cursor: nwse-resize;
            border: 2.5px solid #b400b4; border-radius: 3px;
            box-shadow: 0 1px 4px rgba(0,0,0,.35); }
  #editCard { margin-top: 12px; border-top: 1px solid #dde5d6; padding-top: 10px; }
  #editCard h2 { margin: 0 0 6px; font-size: 15px; color: #2e5d33; }
  header svg { align-self: center; flex: 0 0 auto; }
  #editTableWrap { overflow-x: auto; }
  #editTable { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  .symbtn { display: inline-flex; align-items: center; justify-content: center;
    min-width: 27px; height: 27px; padding: 1px 3px; background: #fff;
    border: 1px solid #c9d2c4; border-radius: 5px; cursor: pointer;
    color: #21301c; vertical-align: middle; }
  .symbtn:hover { border-color: #b400b4; }
  .symbtn svg { display: block; }
  .symbtn .symlab { font-size: 11px; color: #51604c; white-space: nowrap; }
  #symPop { position: fixed; z-index: 60; width: 344px; max-width: 94vw;
    max-height: 48vh; overflow-y: auto; background: #fff;
    border: 1px solid #c9d2c4; border-radius: 10px;
    box-shadow: 0 6px 24px rgba(0,0,0,.28); padding: 8px; }
  #symPop .popTitle { font-size: 12px; color: #51604c; margin: 2px 2px 6px; }
  #symPop .grpTitle { font-size: 11px; color: #7a8774; margin: 7px 2px 4px; }
  #symPop .clearTile { display: flex; width: 100%; align-items: center;
    gap: 6px; padding: 6px 8px; margin-bottom: 4px; font-size: 12.5px;
    background: #fff; border: 1px solid #e2e8dc; border-radius: 7px;
    cursor: pointer; color: #51604c; text-align: left; }
  #symPop .clearTile:hover { background: #f2f5ee; }
  #symPop .clearTile.sel { background: #fdf0fa; border-color: #b400b4; }
  .symgrid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 4px; }
  .symtile { display: flex; flex-direction: column; align-items: center;
    gap: 1px; padding: 4px 1px 3px; background: #fff;
    border: 1px solid #eef1ea; border-radius: 7px; cursor: pointer;
    color: #21301c; }
  .symtile:hover { background: #f2f5ee; }
  .symtile.sel { background: #fdf0fa; border-color: #b400b4;
    box-shadow: 0 0 0 1px #b400b4 inset; }
  .symtile .tn { font-size: 9px; line-height: 1.15; color: #51604c;
    max-width: 100%; overflow: hidden; text-overflow: ellipsis;
    white-space: nowrap; }
  #symPop .popNote { font-size: 11px; color: #7a8774; margin: 7px 2px 1px;
    line-height: 1.45; }
  #editTable th, #editTable td { border: 1px solid #dfe5da; padding: 3px 4px;
    text-align: center; }
  #editTable th { background: #eef3ea; color: #2e5d33; font-weight: 600; }
  #editTable input, #editTable select { padding: 4px 5px; font-size: 12.5px;
    border-radius: 5px; }
  #editTable td.leg { color: #7a8774; white-space: nowrap; }
  #applyEdits { margin-top: 10px; width: 100%; padding: 10px; font-size: 14.5px;
    background: #b400b4; color: #fff; border: 0; border-radius: 9px; cursor: pointer; }
  #applyEdits:disabled { background: #cfa8cf; cursor: wait; }
  .sfmark { width: 27px; height: 27px; display: flex; align-items: center;
            justify-content: center; font-size: 20px; font-weight: bold;
            color: #b400b4; text-shadow: 0 0 3px #fff, 0 0 3px #fff,
            0 0 3px #fff; pointer-events: none; }
  .ptmark { width: 23px; height: 23px; border-radius: 50%; background: #b400b4;
            color: #fff; font-size: 12.5px; font-weight: bold;
            display: flex; align-items: center; justify-content: center;
            border: 2px solid #fff; box-shadow: 0 1px 4px rgba(0,0,0,.4); }
  @media (max-width: 760px) {
    main { flex-direction: column; }
    #mapWrap { flex: 0 0 52vh; }
    aside { flex: 1 1 auto; border-left: 0; }
  }
</style>
</head>
<body>
<header>
  <svg width="30" height="30" viewBox="0 0 100 100" aria-label="Finch 徽标">
    <polygon points="30,62 6,86 16,90 38,72" fill="#22482A"/>
    <ellipse cx="44" cy="56" rx="31" ry="23" transform="rotate(-16 44 56)" fill="#2E5D33"/>
    <ellipse cx="66" cy="50" rx="10" ry="13" transform="rotate(-16 66 50)" fill="#C8433C" opacity="0.85"/>
    <ellipse cx="40" cy="53" rx="18" ry="10" transform="rotate(-16 40 53)" fill="#7FA663"/>
    <circle cx="74" cy="36" r="15.5" fill="#C8433C"/>
    <polygon points="87.5,33.5 100,40 86.5,44.5" fill="#E8862E"/>
    <circle cx="77.5" cy="31.5" r="3.2" fill="#ffffff"/>
    <circle cx="78" cy="31.5" r="1.8" fill="#1a1a1a"/>
    <line x1="5" y1="86" x2="78" y2="92" stroke="#7A4E22" stroke-width="4" stroke-linecap="round"/>
  </svg>
  <h1>🧭 定向越野地图生成器 <span style="background:#C2185B;color:#fff;border-radius:999px;padding:2px 12px;font-size:15px;vertical-align:middle;white-space:nowrap">__ENGINE_VERSION__ 新版</span></h1>
  <p>左侧地图选范围，右侧设参数 — 数据全球覆盖（OpenStreetMap；高程：加拿大 LiDAR / 其余 Copernicus DEM GLO-30） · 版本 __ENGINE_VERSION__</p>
  <p style="background:#fdf6e3;color:#6b5410;border:1px solid #e5c07b;border-radius:8px;padding:6px 10px;font-size:13px;margin:6px 0 0">🆕 <b>__ENGINE_VERSION__ 混合候选整理版</b>：Claude v6.69 底座＋Finch 机制（放松判级、文献判级门、草坪切分/平滑、判级面让草坪、green_ground 地面证据收紧、道路融合修复、圆滑 A 小圆角、裁定侧车接回、矿坑花园 520 优先）；三守卫齐全（侧车完整性、交付门真判定、无覆盖互斥差分）；生成图页脚标注版本号。已知差距：520 少认约 28k m²、冠下草坪、410 少判、绿过涂约 1.4×、QE 单站迁移未验，见 RELEASE-NOTES-v6.70.md。</p>
</header>
<main>
  <div id="mapWrap">
    <div id="map"></div>
    <div id="searchBar">
      <input id="q" placeholder="搜索城市、公园、学校…（全球范围）">
      <button id="searchBtn">搜索</button>
    </div>
    <div id="cross"></div>
    <div id="extentInfo">紫色虚线框 = 出图范围<br>移动地图，把框对准目标区域</div>
  </div>
  <aside>
<!--DEP-BANNER-->
    <div class="card">
      <h2>制图参数</h2>
      <label>地图标题（可空，默认用搜索到的地名）</label>
      <input id="name" placeholder="例如：Pacific Spirit Park">
      <div class="row">
        <div><label>比例尺</label>
          <select id="scale">
            <option value="4000">1:4000（短距离）</option>
            <option value="5000">1:5000</option>
            <option value="7500" selected>1:7500</option>
            <option value="10000">1:10000</option>
            <option value="15000">1:15000</option>
          </select></div>
      </div>
      <div class="row">
        <div><label>等高距（米）</label>
          <select id="interval">
            <option value="2">2</option>
            <option value="2.5">2.5</option>
            <option value="5" selected>5</option>
            <option value="7.5">7.5</option>
            <option value="10">10</option>
          </select></div>
        <div><label>图式风格</label>
          <select id="style">
            <option value="auto" selected>自动（按比例尺）</option>
            <option value="forest">林地 ISOM</option>
            <option value="sprint">短距离 ISSprOM</option>
          </select></div>
      </div>
      <div class="row">
        <div><label>赛制模式</label>
          <select id="mode">
            <option value="normal" selected>普通（按顺序连线）</option>
            <option value="score">积分赛 Score（自由取点）</option>
          </select></div>
        <div><label>限时（分钟，仅积分赛）</label>
          <input type="number" id="timeLimit" min="1" max="600"
                 placeholder="例如 60，可空"></div>
      </div>
      <p class="hint">积分赛：图上不连线、只标代码；分值按代码自动定
        （11x=10 分、12x=20 分、13x=30 分、14x=40 分……），
        说明表多一列「分值」并在表头印总分值与限时。</p>
      <div class="row">
        <div><label>磁偏角（度，东偏为正，可空）</label>
          <input type="number" id="declination" step="0.1"
                 min="-40" max="40" placeholder="留空 = 自动计算">
          <div id="declAuto" style="font-size:12px;color:#51604c;margin-top:3px">自动值：—</div></div>
      </div>
      <div class="row">
        <div><label>磁北线颜色</label>
          <input type="color" id="northColor" value="#009ee0"></div>
        <div><label>磁北线线宽（pt）</label>
          <input type="number" id="northWidth" step="0.05"
                 min="0.1" max="2" value="0.40"></div>
        <div><label>磁北线间距（可空）</label>
          <input type="number" id="northSpacing" step="1" min="1"
                 placeholder="短距离 mm / 林地 m"></div>
      </div>
      <p class="hint">磁偏角按世界磁场模型 WMM2025 依图心与日期自动
        计算：地形按磁偏角校正后出图，图面竖直即磁北（不是把竖直
        定义成磁北）。磁北线颜色/线宽/间距可调，默认是现行红色。</p>
      <label>检查点（自己在左侧地图上点选，可以不选）</label>
      <div id="customBox">
        <div class="modeRow" style="margin-top:2px">
          <label><input type="radio" name="ptype" value="pt" checked> 检查点</label>
          <label><input type="radio" name="ptype" value="start"> 起点 ▲</label>
          <label><input type="radio" name="ptype" value="finish"> 终点 ◎</label>
        </div>
        <div id="ptCount" style="font-size:13px;color:#51604c;margin-top:5px">已选 0 个检查点（不选也可以出图，出无路线底图）</div>
        <div id="sfInfo" style="font-size:13px;color:#51604c">起点：自动　终点：自动</div>
        <div class="btns">
          <button id="undoPt" type="button">撤销上一个</button>
          <button id="clearPt" type="button">清空点位，重新开始</button>
        </div>
      </div>
      <button id="fitBtn">让地图适配出图范围</button>
      <button id="go">生成地图</button>
      <div id="status"></div>
      <div id="editCard" style="display:none">
        <h2>检查点说明表（在右侧填写）</h2>
        <div id="editTableWrap"><table id="editTable"></table></div>
        <div id="symPop" style="display:none"></div>
        <datalist id="descList">
          <option value="小径交汇处"></option><option value="小径拐弯处"></option>
          <option value="小径旁"></option><option value="小径与溪流交汇处"></option>
          <option value="水边"></option><option value="独立树"></option>
          <option value="长凳"></option><option value="饮水点"></option>
          <option value="泉"></option><option value="巨石"></option>
          <option value="小丘"></option><option value="凹地"></option>
          <option value="门"></option><option value="野餐桌"></option>
          <option value="喷泉"></option><option value="水塔"></option>
          <option value="建筑北东角"></option><option value="建筑北西角"></option>
          <option value="建筑南东角"></option><option value="建筑南西角"></option>
          <option value="标记点"></option>
        </datalist>
        <p class="hint" id="editNote"></p>
        <button id="applyEdits">按修改重新出图</button>
      </div>
    </div>
    <div class="card" id="result" style="display:none">
      <h2>生成结果</h2>
      <img id="preview" alt="生成的定向地图">
      <div class="dl">
        <a id="dlPng" href="#" download>PNG</a>
        <a id="dlPdf" href="#" download>PDF（打印）</a>
        <a id="dlTxt" href="#" download>检查点说明</a>
        <a id="dlDescPng" href="#" download style="display:none">图形说明表 PNG</a>
        <a id="dlDescPdf" href="#" download style="display:none">图形说明表 PDF</a>
        <a id="dlCourseXml" href="#" download style="display:none">IOF 赛道 XML</a>
        <a id="dlOmap" href="#" download style="display:none">OOM 工程 .omap ★新</a>
        <a id="dlAudit" href="#" download style="display:none">检查报告 TXT</a>
        <a id="dlSurvey" href="#" download style="display:none">核勘清单 TXT ★新</a>
        <a id="dlSurveyJson" href="#" download style="display:none">核勘清单 JSON ★新</a>
        <a id="dlSurveyTable" href="#" style="display:none">实勘明细表（可打印）★新</a>
        <a id="dlMapqc" href="#" download style="display:none">地图质检 TXT ★新</a>
        <a id="dlMapqcJson" href="#" download style="display:none">地图质检 JSON ★新</a>
        <a id="dlDiagCanopy" href="#" download style="display:none">诊断图一 · 冠层覆盖（点云实测）★新</a>
        <a id="dlDiagPass" href="#" download style="display:none">诊断图二 · 通行性预测/置信度 ★新</a>
      </div>
      <div id="auditBox" style="display:none;margin-top:10px"></div>
    </div>
  </aside>
</main>
<script src="/static/maplibre-gl.js"></script>
<script>
const $ = id => document.getElementById(id);
let lastName = "";
if (typeof maplibregl === "undefined") {
  // 地图库未能加载（本地文件缺失等极端情况）：明确提示，不静默塌版
  document.getElementById("map").innerHTML =
    "<div style='padding:28px;font-size:16px;color:#b00020'>地图库加载失败，请刷新页面重试</div>";
  throw new Error("MapLibre GL JS failed to load");
}
const map = new maplibregl.Map({
  container: "map",
  style: {
    version: 8,
    sources: { osm: { type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256, attribution: "© OpenStreetMap contributors" } },
    layers: [{ id: "osm", type: "raster", source: "osm" }]
  },
  center: [-123.2173, 49.2575], zoom: 13.5
});
map.addControl(new maplibregl.NavigationControl(), "top-right");
map.addControl(new maplibregl.ScaleControl({ maxWidth: 120 }), "bottom-right");

let boxW = 0.208 * (+$("scale").value);   // 出图框地面宽度（米），可拖角改变
let boxH = boxW * 180 / 208;   // 出图框地面高度（米）：v6.30 起宽高独立，不再锁定纸面长宽比
// 出图恒北上（v6.17 起图框旋转整体取消），选框为正南北向矩形。
function extentRing() {
  const c = map.getCenter();
  const wM = boxW, hM = boxH;
  const kx = 111320 * Math.cos(c.lat * Math.PI / 180), ky = 110574;
  const ring = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([su, sv]) => {
    const ex = su * wM / 2, ey = sv * hM / 2;
    return [c.lng + ex / kx, c.lat + ey / ky];
  });
  ring.push(ring[0].slice());
  return { ring, wM, hM, c };
}
function fmtDist(m) { return m >= 1000 ? (m / 1000).toFixed(2) + " km" : Math.round(m) + " m"; }
function effScale() { return Math.round(boxW / 0.208); }
let corners = [];
let cornerDragging = false;
function updateExtent() {
  if (!map.getSource("extent")) return;
  const e = extentRing();
  map.getSource("extent").setData({ type: "Feature",
    geometry: { type: "Polygon", coordinates: [e.ring] } });
  // v6.30: dragging a corner must not fight MapLibre's own drag
  // bookkeeping — repositioning the dragged marker mid-drag made
  // the box run away from the pointer. Markers snap on dragend.
  if (!cornerDragging) corners.forEach((mk, i) => mk.setLngLat(e.ring[i]));
  $("extentInfo").innerHTML =
    "紫色虚线框 = 出图范围（拖四角缩放 · 双击定位）<br>中心 " +
    e.c.lat.toFixed(5) + ", " + e.c.lng.toFixed(5) +
    "<br>范围 " + fmtDist(e.wM) + " × " + fmtDist(e.hM) +
    " · 1:" + $("scale").value +
    "（纸面约 " + Math.round(e.wM / (+$("scale").value) * 1000) + " × " +
    Math.round(e.hM / (+$("scale").value) * 1000) + " mm）";
}
const CORNER_SX = [-1, 1, 1, -1], CORNER_SY = [-1, -1, 1, 1];
function onCornerDrag(mk, i) {
  // v6.30 自由缩放：宽、高各自跟随被拖角在该轴上的偏移，
  // 不再按对角线等比放大（用户要求「随意放大缩小，而不是
  // 非要等距正方形放大缩小」）。拖过中心时钳到最小边长，
  // 不翻框。图心不动（框心恒为图心）。
  const c = map.getCenter();
  const kx = 111320 * Math.cos(c.lat * Math.PI / 180), ky = 110574;
  const p = mk.getLngLat();
  const ex = (p.lng - c.lng) * kx, ey = (p.lat - c.lat) * ky;
  const clampM = (v) => Math.min(30000, Math.max(150, v));
  boxW = clampM(2 * ex * CORNER_SX[i]);
  boxH = clampM(2 * ey * CORNER_SY[i]);
  updateExtent();
}
map.on("load", () => {
  map.addSource("extent", { type: "geojson",
    data: { type: "Feature", geometry: { type: "Polygon", coordinates: [[]] } } });
  map.addLayer({ id: "extent-fill", type: "fill", source: "extent",
    paint: { "fill-color": "#b400b4", "fill-opacity": 0.07 } });
  map.addLayer({ id: "extent-line", type: "line", source: "extent",
    paint: { "line-color": "#b400b4", "line-width": 2, "line-dasharray": [2, 1.4] } });
  for (let i = 0; i < 4; i++) {
    const el = document.createElement("div");
    el.className = "corner";
    const mk = new maplibregl.Marker({ element: el, draggable: true })
      .setLngLat([0, 0]).addTo(map);
    mk.on("dragstart", () => { cornerDragging = true; });
    mk.on("drag", () => onCornerDrag(mk, i));
    mk.on("dragend", () => { cornerDragging = false; updateExtent(); });
    corners.push(mk);
  }
  updateExtent();
});
map.on("move", updateExtent);
// v6.30: double-click = position here (box is centred on the view).
map.doubleClickZoom.disable();
map.on("dblclick", (e) => { map.jumpTo({ center: e.lngLat }); });
// 磁偏角自动值展示（WMM2025，后端 /declination 离线计算）：
// 随图心变化刷新；用户在输入框手填则以手填为准（留空 = 自动）。
async function refreshDecl() {
  const c = map.getCenter();
  try {
    const r = await fetch("/declination?lat=" + c.lat.toFixed(6) +
                          "&lon=" + c.lng.toFixed(6));
    const d = await r.json();
    if (d.ok) {
      $("declAuto").textContent = "自动值：" +
        (d.decl >= 0 ? "+" : "") + d.decl.toFixed(1) +
        "°（按图心计算，WMM2025）";
    }
  } catch (e) { /* 展示失败不阻塞出图 */ }
}
map.on("moveend", refreshDecl);
map.on("load", refreshDecl);
$("scale").addEventListener("change", () => {
  // v6.9：比例尺与选框互不联动 — 改比例尺不动已划好的范围，
  // 出图时纸面大小随「范围 × 比例尺」自动调整。
  updateExtent();
});
$("mode").addEventListener("change", () => {
  // 切换赛制时，预填说明表跟着换（积分赛多一列分值、默认代码 111 起）
  if (tableSource === "pre") syncPreTable();
});
$("fitBtn").onclick = () => {
  const e = extentRing();
  map.fitBounds([e.ring[0], e.ring[2]], { padding: 30 });
};

async function doSearch() {
  const q = $("q").value.trim();
  if (!q) return;
  $("status").textContent = "正在搜索…";
  try {
    const r = await fetch("/geocode?q=" + encodeURIComponent(q));
    const data = await r.json();
    if (!data.length) { $("status").textContent = "没找到这个地点，换个名字试试。"; return; }
    const d = data[0];
    lastName = d.name || d.display_name.split(",")[0];
    if (!$("name").value.trim()) $("name").value = lastName;
    map.flyTo({ center: [+d.lon, +d.lat], zoom: Math.max(map.getZoom(), 14) });
    $("status").textContent = "已定位：" + d.display_name;
  } catch (e) {
    $("status").textContent = "搜索出错：" + e.message;
  }
}
$("searchBtn").onclick = doSearch;
$("q").addEventListener("keydown", e => { if (e.key === "Enter") doSearch(); });

let userPts = [], ptMarkers = [];
let startPt = null, finishPt = null;
let sfMarkers = { start: null, finish: null };
let placeStack = [];   // {kind:'pt'|'start'|'finish', prev:{lat,lon}|null}
function refreshPtCount() {
  syncPreTable();
  $("ptCount").textContent = "已选 " + userPts.length + " 个检查点" +
    (userPts.length === 0 ? "（不选也可以出图，出无路线底图）" : "");
  $("sfInfo").textContent = "起点：" + (startPt ? "已指定 ▲" : "自动") +
    "　终点：" + (finishPt ? "已指定 ◎" : "自动");
}
function addPtMarker(lngLat, n) {
  const el = document.createElement("div");
  el.className = "ptmark"; el.textContent = n;
  ptMarkers.push(new maplibregl.Marker({ element: el })
    .setLngLat(lngLat).addTo(map));
}
function setSfMarker(which, pt) {
  if (sfMarkers[which]) { sfMarkers[which].remove(); sfMarkers[which] = null; }
  if (!pt) return;
  const el = document.createElement("div");
  el.className = "sfmark";
  el.textContent = which === "start" ? "▲" : "◎";
  sfMarkers[which] = new maplibregl.Marker({ element: el })
    .setLngLat([pt.lon, pt.lat]).addTo(map);
}
map.on("click", e => {
  const ext = extentRing();
  const sw = ext.ring[0], ne = ext.ring[2];
  if (e.lngLat.lng < sw[0] || e.lngLat.lng > ne[0] ||
      e.lngLat.lat < sw[1] || e.lngLat.lat > ne[1]) {
    $("status").textContent = "这个点在紫色框外，请点在框内。";
    return;
  }
  if (freshStartPending) {
    clearCustomPoints();
    $("status").textContent = "已自动清掉上一条路线，从 1 号开始新路线。";
  }
  const pt = { lat: +e.lngLat.lat.toFixed(6), lon: +e.lngLat.lng.toFixed(6) };
  const ptype = document.querySelector('input[name="ptype"]:checked').value;
  if (ptype === "start") {
    placeStack.push({ kind: "start", prev: startPt });
    startPt = pt; setSfMarker("start", pt);
  } else if (ptype === "finish") {
    placeStack.push({ kind: "finish", prev: finishPt });
    finishPt = pt; setSfMarker("finish", pt);
  } else {
    if (userPts.length >= 20) {
      $("status").textContent = "最多 20 个检查点。";
      return;
    }
    placeStack.push({ kind: "pt", prev: null });
    userPts.push(pt);
    addPtMarker(e.lngLat, userPts.length);
  }
  refreshPtCount();
});
$("undoPt").onclick = () => {
  const last = placeStack.pop();
  if (!last) return;
  if (last.kind === "pt") {
    userPts.pop();
    const m = ptMarkers.pop(); if (m) m.remove();
  } else if (last.kind === "start") {
    startPt = last.prev; setSfMarker("start", startPt);
  } else {
    finishPt = last.prev; setSfMarker("finish", finishPt);
  }
  refreshPtCount();
};
function clearCustomPoints() {
  userPts = []; ptMarkers.forEach(m => m.remove()); ptMarkers = [];
  startPt = null; finishPt = null; placeStack = [];
  setSfMarker("start", null); setSfMarker("finish", null);
  preEdits = null; tableSource = null; freshStartPending = false;
  refreshPtCount();
}
$("clearPt").onclick = clearCustomPoints;
map.getCanvas().style.cursor = "crosshair";

let currentJob = null, currentRows = null, editInputs = [];
const SIDES = [["auto", "自动"], ["C", "中心"], ["N", "北侧"], ["NE", "东北"],
  ["E", "东侧"], ["SE", "东南"], ["S", "南侧"], ["SW", "西南"],
  ["W", "西侧"], ["NW", "西北"]];
let tableSource = null, preEdits = null;
let tableMode = "normal";   // 当前说明表的赛制（积分赛时多一列分值）
let freshStartPending = false;  // 自选路线生成成功后，下一次点图自动重开新路线
function scorePoints(code) {
  // 与后端 course_audit.score_points 同一口径：110–199 按十位定分
  code = parseInt(code, 10);
  if (isNaN(code) || code < 110 || code > 199) return 0;
  return (Math.floor(code / 10) - 10) * 10;
}

// == SYMBOL PICKER CORE (pure, no DOM) ==
// 紫笔式符号选择器核心：词表与服务端 desc_sheet.py 同口径，符号盘
// 构成与编辑器 Phase G 完全一致（C=kind C、D=kind D 去重取 2018、
// E=外形+第二特征两组、G=kind G、H=kind H）。符号几何来自随包
// symbols.json（Purple Pen © Peter Golde，BSD 条款），在此按
// iofGeometry 同规则（y 取负翻转、贝塞尔 1+3k 点列）转成 SVG。
const C_MAP_JS = {"1,0": "0.1N", "2,0": "0.2NE", "2,1": "0.1E",
  "2,2": "0.2SE", "1,2": "0.1S", "0,2": "0.2SW", "0,1": "0.1W",
  "0,0": "0.2NW", "1,1": "0.5"};
const D_MAP_JS = {"独立树": "4.9", "泉": "3.10", "巨石": "2.4",
  "小丘": "1.9", "凹地": "1.12", "山洞": "2.3", "水塔": "5.15",
  "高塔": "5.15", "小径旁": "5.2", "小径交汇处": "5.2",
  "小径与溪流交汇处": "5.2", "小径拐弯处": "5.2"};
const E_MAP_JS = {"浅": "8.2", "深": "8.3", "长满植被": "8.4",
  "开阔": "8.5", "石质": "8.6", "沼泽": "8.7", "沙质": "8.8",
  "倒塌": "8.11"};
const H_MAP_JS = {"急救站": "12.1", "饮水站": "12.2",
  "无线电检查点": "12.3", "人工检查站": "12.4"};
const G_SIDE_MAP_JS = {"N": "11.1N", "NE": "11.1NE", "E": "11.1E",
  "SE": "11.1SE", "S": "11.1S", "SW": "11.1SW", "W": "11.1W",
  "NW": "11.1NW"};
const G_TEXT_MAP_JS = {"北侧": "11.1N", "东侧": "11.1E", "南侧": "11.1S",
  "西侧": "11.1W", "顶部": "11.11", "脚下": "11.13", "弯处": "11.7",
  "之间": "11.15"};
// 双胞胎回写表（编辑器 Phase G 同规则：有词表对应词写词，
// 如 2.4→巨石；无对应词写符号中文名，如 2.10→壕沟）
const D_TWIN_JS = {"4.9": "独立树", "3.10": "泉", "2.4": "巨石",
  "1.9": "小丘", "1.12": "凹地", "2.3": "山洞", "5.15": "水塔",
  "5.2": "小径旁"};
const C_TWIN_JS = {"0.1N": "1,0", "0.2NE": "2,0", "0.1E": "2,1",
  "0.2SE": "2,2", "0.1S": "1,2", "0.2SW": "0,2", "0.1W": "0,1",
  "0.2NW": "0,0", "0.5": "1,1"};
function revFirst(m) {
  const o = {};
  for (const k of Object.keys(m)) if (!(m[k] in o)) o[m[k]] = k;
  return o;
}
const E_TWIN_JS = revFirst(E_MAP_JS);
const H_TWIN_JS = revFirst(H_MAP_JS);
const G_TWIN_JS = {"11.11": "顶部", "11.13": "脚下", "11.7": "弯处",
  "11.15": "之间"};
function cmpSymIds(a, b) {
  const pa = a.split("."), pb = b.split(".");
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const sa = pa[i] ?? "", sb = pb[i] ?? "";
    const na = parseInt(sa, 10), nb = parseInt(sb, 10);
    if (!isNaN(na) && !isNaN(nb) && na !== nb) return na - nb;
    if (sa !== sb) return sa < sb ? -1 : 1;
  }
  return 0;
}
function pickSymEntry(entries) {
  return entries.find(e => e.standard && e.standard.includes("2018")) ||
         entries.find(e => e.standard == null) || entries[0];
}
function uniqueSymByKind(symbols, kind) {
  const groups = {};
  for (const s of symbols) {
    if (s.kind !== kind) continue;
    (groups[s.id] = groups[s.id] || []).push(s);
  }
  return Object.values(groups).map(pickSymEntry)
    .sort((x, y) => cmpSymIds(x.id, y.id));
}
function symEntryById(symbols, id) {
  const g = symbols.filter(s => s.id === id);
  return g.length ? pickSymEntry(g) : null;
}
function paletteForCol(col, symbols) {
  if (col === "c") return [{ symbols: uniqueSymByKind(symbols, "C") }];
  if (col === "d") return [{ symbols: uniqueSymByKind(symbols, "D") }];
  if (col === "e") return [
    { title: "外形", symbols: uniqueSymByKind(symbols, "E") },
    { title: "第二特征", symbols: uniqueSymByKind(symbols, "D") }];
  if (col === "g") return [{ symbols: uniqueSymByKind(symbols, "G") }];
  if (col === "h") return [{ symbols: uniqueSymByKind(symbols, "H") }];
  return [];
}
function _r2(n) { return Math.round(n * 100) / 100; }
function _spt(p) { return _r2(p[0]) + " " + _r2(-p[1]); }
function _circlePath(cx, cy, r) {   // cy 已是 y-down 空间坐标
  return "M " + _r2(cx - r) + " " + _r2(cy) +
    " A " + r + " " + r + " 0 0 1 " + _r2(cx + r) + " " + _r2(cy) +
    " A " + r + " " + r + " 0 0 1 " + _r2(cx - r) + " " + _r2(cy) + " Z";
}
function strokePathSpec(st) {
  const pts = st.points;
  const cap = st.ends === "flat" ? "butt" : "round";
  const join = st.corners === "sharp" ? "miter" : "round";
  switch (st.type) {
    case "disc":
      return { d: _circlePath(pts[0][0], -pts[0][1], st.radius || 0),
               fill: true, width: 0 };
    case "circle":
      return { d: _circlePath(pts[0][0], -pts[0][1], st.radius || 0),
               fill: false, width: st.thickness ?? 10 };
    case "polyline":
      return { d: "M " + pts.map(_spt).join(" L "), fill: false,
               width: st.thickness ?? 10, cap, join };
    case "polygon":
      return { d: "M " + pts.map(_spt).join(" L ") + " Z", fill: false,
               width: st.thickness ?? 10, join };
    case "filled-polygon":
      return { d: "M " + pts.map(_spt).join(" L ") + " Z",
               fill: true, width: 0 };
    case "polybezier":
    case "filled-polybezier": {
      let d = "M " + _spt(pts[0]);
      for (let i = 1; i + 2 <= pts.length - 1; i += 3)
        d += " C " + _spt(pts[i]) + " " + _spt(pts[i + 1]) + " " +
             _spt(pts[i + 2]);
      const filled = st.type === "filled-polybezier";
      return { d: filled ? d + " Z" : d, fill: filled,
               width: filled ? 0 : (st.thickness ?? 10), cap };
    }
  }
  return { d: "", fill: false, width: 0 };
}
function symSvg(sym, px) {
  const w = sym.box.width, hgt = sym.box.height;
  const width = Math.round(px * w / hgt * 100) / 100;
  let inner = "";
  for (const st of sym.strokes) {
    const p = strokePathSpec(st);
    if (!p.d) continue;
    inner += p.fill
      ? '<path d="' + p.d + '" fill="currentColor" stroke="none"/>'
      : '<path d="' + p.d + '" fill="none" stroke="currentColor" ' +
        'stroke-width="' + p.width + '" stroke-linecap="' +
        (p.cap || "round") + '" stroke-linejoin="' +
        (p.join || "round") + '"/>';
  }
  return '<svg viewBox="' + (-w / 2) + " " + (-hgt / 2) + " " + w + " " +
    hgt + '" width="' + width + '" height="' + px + '">' + inner + "</svg>";
}
function twinUpdates(col, entry) {
  // 选符号的回写：显式 id 必写；文字写双胞胎词，无词写符号中文名
  const zh = entry.name_zh_cn || entry.id;
  if (col === "c") {
    const u = { c_sym: entry.id };
    if (C_TWIN_JS[entry.id]) u.c = C_TWIN_JS[entry.id];
    return u;
  }
  if (col === "d")
    return { d_sym: entry.id, desc: D_TWIN_JS[entry.id] || zh };
  if (col === "e")
    return { e_sym: entry.id,
             e: E_TWIN_JS[entry.id] || D_TWIN_JS[entry.id] || zh };
  if (col === "g") {
    const m = /^11\\.1(N|NE|E|SE|S|SW|W|NW)$/.exec(entry.id);
    if (m) return { g_sym: entry.id, side: m[1], g: "" };
    return { g_sym: entry.id, g: G_TWIN_JS[entry.id] || zh };
  }
  if (col === "h")
    return { h_sym: entry.id, h: H_TWIN_JS[entry.id] || zh };
  return {};
}
function clearUpdates(col, pre) {
  if (col === "c") return { c_sym: "", c: pre ? null : "none" };
  if (col === "d") return { d_sym: "", desc: "" };
  if (col === "e") return { e_sym: "", e: "" };
  if (col === "g") return { g_sym: "", g: "", side: "auto" };
  if (col === "h") return { h_sym: "", h: "" };
  return {};
}
function resolvedSymId(col, st) {
  // 单元格当前应显示的符号 id（与 desc_sheet 渲染优先级同口径）
  if (col === "c") return st.c_sym || C_MAP_JS[st.c] || "";
  if (col === "d") {
    if (st.d_sym) return st.d_sym;
    if (D_MAP_JS[st.desc]) return D_MAP_JS[st.desc];
    const d = String(st.desc || "");
    if (d.startsWith("建筑") && d.endsWith("角") && d.length === 5)
      return "5.11";
    return "";
  }
  if (col === "e") return st.e_sym || E_MAP_JS[st.e] || "";
  if (col === "g") {
    if (st.g_sym) return st.g_sym;
    const d = String(st.desc || "");
    const dirs = {"北东": "NE", "北西": "NW", "南东": "SE", "南西": "SW"};
    if (d.startsWith("建筑") && d.endsWith("角") && d.length === 5 &&
        dirs[d.slice(2, 4)]) return "11.5" + dirs[d.slice(2, 4)];
    return G_SIDE_MAP_JS[st.side] || G_TEXT_MAP_JS[st.g] || "";
  }
  if (col === "h") return st.h_sym || H_MAP_JS[st.h] || "";
  return "";
}
// == END SYMBOL PICKER CORE ==

let SYMBOLS = null;    // 随包 symbols.json 的符号数组（异步加载）
let symState = [];     // 与说明表行平行的符号/附加字段状态
let popCtx = null;     // 当前打开的符号盘 {col, idx}
fetch("/files/symbols.json").then(r => r.json()).then(d => {
  SYMBOLS = d.symbols || null;
  refreshAllSymBtns();
}).catch(() => { SYMBOLS = null; });

function rowView(i) {
  const st = symState[i] || {}, inp = editInputs[i] || {};
  return Object.assign({}, st, {
    desc: inp.desc ? inp.desc.value.trim() : "",
    side: inp.side ? inp.side.value : "auto"
  });
}
function symBtnHtml(col, i) {
  return '<button type="button" class="symbtn" id="epick-' + col + i +
    '" title="点开符号盘（' + col.toUpperCase() + ' 栏）"></button>';
}
function refreshSymBtn(col, i) {
  const btn = document.getElementById("epick-" + col + i);
  if (!btn) return;
  const st = symState[i] || {}, view = rowView(i);
  const id = SYMBOLS ? resolvedSymId(col, view) : "";
  const entry = (SYMBOLS && id) ? symEntryById(SYMBOLS, id) : null;
  if (entry) {
    btn.innerHTML = symSvg(entry, 19);
    btn.title = "点开符号盘（" + col.toUpperCase() + " 栏）：现为 " +
      id + " " + (entry.name_zh_cn || "");
    return;
  }
  let lab = "选符号";
  if (col === "c")
    lab = st.c == null ? "自动" : (st.c === "none" ? "无" : "选符号");
  else if (col === "e") lab = st.e || "选符号";
  else if (col === "g")
    lab = st.g || (view.side === "C" ? "中心" : "选符号");
  else if (col === "h") lab = st.h || "选符号";
  btn.innerHTML = '<span class="symlab">' +
    String(lab).replace(/</g, "&lt;") + "</span>";
  btn.title = "点开符号盘（" + col.toUpperCase() + " 栏）";
}
function refreshAllSymBtns() {
  symState.forEach((st, i) =>
    ["c", "d", "e", "g", "h"].forEach(col => refreshSymBtn(col, i)));
}
function applySymUpdates(u, i) {
  const st = symState[i], inp = editInputs[i] || {};
  for (const k of Object.keys(u)) {
    if (k === "desc") { if (inp.desc) inp.desc.value = u.desc; }
    else if (k === "side") { if (inp.side) inp.side.value = u.side; }
    else st[k] = u[k];
  }
  ["c", "d", "e", "g", "h"].forEach(col => refreshSymBtn(col, i));
}
function closeSymPop() {
  $("symPop").style.display = "none";
  popCtx = null;
}
function openSymPop(col, i, anchor) {
  if (!SYMBOLS) {
    $("status").textContent = "符号数据还没加载好，请稍等一下再点。";
    return;
  }
  if (popCtx && popCtx.col === col && popCtx.idx === i) {
    closeSymPop();
    return;
  }
  popCtx = { col, idx: i };
  const pop = $("symPop");
  const view = rowView(i);
  const curId = resolvedSymId(col, view);
  const colName = { c: "C 栏 · 旗与特征的相对方位",
    d: "D 栏 · 特征", e: "E 栏 · 外形 / 第二特征",
    g: "G 栏 · 旗位", h: "H 栏 · 特殊说明" }[col];
  const colText = { c: "", d: view.desc, e: view.e, g: view.g,
                    h: view.h }[col] || "";
  let h = '<div class="popTitle">选择符号 — ' + colName + "</div>";
  h += '<button type="button" class="clearTile' +
    (!curId && !colText ? " sel" : "") +
    '" id="symClear">✕ 清除（空）</button>';
  paletteForCol(col, SYMBOLS).forEach(grp => {
    if (grp.title) h += '<div class="grpTitle">' + grp.title + "</div>";
    h += '<div class="symgrid">';
    grp.symbols.forEach(en => {
      h += '<button type="button" class="symtile' +
        (en.id === curId ? " sel" : "") + '" data-sym="' + en.id +
        '" title="' + en.id + " " + (en.name_zh_cn || "") + '">' +
        symSvg(en, 21) + '<span class="tn">' +
        String(en.name_zh_cn || en.id).replace(/</g, "&lt;") +
        "</span></button>";
    });
    h += "</div>";
  });
  h += '<p class="popNote">IOF 检查点说明符号（2018/2024）；选中即' +
    "同时写入图形与词表文字，图形说明表与文字说明不会不一致。</p>";
  pop.innerHTML = h;
  pop.style.display = "block";
  const r = anchor.getBoundingClientRect();
  const w = Math.min(344, innerWidth * 0.94);
  pop.style.left =
    Math.max(6, Math.min(r.left, innerWidth - w - 8)) + "px";
  let top = r.bottom + 5;
  if (top + innerHeight * 0.48 > innerHeight)
    top = Math.max(6, r.top - innerHeight * 0.48 - 5);
  pop.style.top = top + "px";
  $("symClear").onclick = () => {
    applySymUpdates(clearUpdates(col, tableSource === "pre"), i);
    closeSymPop();
  };
  pop.querySelectorAll(".symtile").forEach(b => {
    b.onclick = () => {
      const en = symEntryById(SYMBOLS, b.getAttribute("data-sym"));
      if (en) applySymUpdates(twinUpdates(col, en), i);
      closeSymPop();
    };
  });
}
document.addEventListener("click", e => {
  const pop = $("symPop");
  if (pop.style.display !== "none" && !pop.contains(e.target) &&
      !(e.target.closest && e.target.closest(".symbtn"))) closeSymPop();
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") closeSymPop();
});
function buildEditTable(rows, job, source) {
  currentJob = job; currentRows = rows; editInputs = []; symState = [];
  tableSource = source;
  closeSymPop();
  const pre = (source === "pre");
  const score = (tableMode === "score");
  const t = $("editTable");
  let h = "<tr><th>#</th><th>代码</th>" + (score ? "<th>分值</th>" : "") +
    "<th>C</th><th>D特征</th><th>E</th><th>F</th><th>G方位</th><th>段长</th></tr>";
  rows.forEach((r, i) => {
    const isCtl = (r.n !== "S" && r.n !== "F");
    symState.push({
      c: (r.c == null) ? (pre ? null : "none") : r.c,
      c_sym: r.c_sym || "", d_sym: r.d_sym || "",
      e_sym: r.e_sym || "", g_sym: r.g_sym || "", h_sym: r.h_sym || "",
      e: r.e || "", g: r.g || "", h: r.h || ""
    });
    h += "<tr><td>" + r.n + "</td>";
    h += "<td>" + (isCtl
      ? '<input type="number" id="ec' + i + '" value="' + (r.code || "") + '" style="width:52px">'
      : "--") + "</td>";
    if (score) {
      h += '<td id="ep' + i + '">' + (isCtl ? scorePoints(r.code) : "—") + "</td>";
    }
    h += "<td>" + (isCtl ? symBtnHtml("c", i) : "") + "</td>";
    h += '<td><span style="display:inline-flex;gap:3px;align-items:center">' +
         '<input id="ed' + i + '" list="descList" ' +
         (pre ? 'placeholder="自动" ' : "") + 'value="' +
         String(r.desc || "").replace(/"/g, "&quot;") +
         '" style="width:84px">' + symBtnHtml("d", i) + "</span></td>";
    h += "<td>" + (isCtl ? symBtnHtml("e", i) : "") + "</td>";
    h += "<td>" + (isCtl
      ? '<input id="ef' + i + '" value="' +
        String(r.f || "").replace(/"/g, "&quot;") +
        '" style="width:38px" placeholder="尺寸">'
      : "") + "</td>";
    h += '<td><span style="display:inline-flex;gap:3px;align-items:center">' +
         '<select id="es' + i + '">' +
         SIDES.map(p => '<option value="' + p[0] + '">' + p[1] + "</option>").join("") +
         "</select>" + symBtnHtml("g", i) + "</span></td>";
    h += '<td class="leg">' + (r.leg != null ? r.leg + " 米" : "—") + "</td></tr>";
  });
  t.innerHTML = h;
  rows.forEach((r, i) => {
    editInputs.push({
      code: document.getElementById("ec" + i),
      desc: document.getElementById("ed" + i),
      f: document.getElementById("ef" + i),
      side: document.getElementById("es" + i)
    });
    if (editInputs[i].side) editInputs[i].side.value = r.side || "auto";
    ["c", "d", "e", "g", "h"].forEach(col => {
      const btn = document.getElementById("epick-" + col + i);
      if (btn) btn.onclick = () => openSymPop(col, i, btn);
      refreshSymBtn(col, i);
    });
    if (editInputs[i].desc) {
      editInputs[i].desc.addEventListener("input", () => {
        // 手改特征文字：此前点选的显式符号随之失效，回落新文字映射
        symState[i].d_sym = "";
        refreshSymBtn("d", i); refreshSymBtn("g", i);
      });
    }
    if (editInputs[i].side) {
      editInputs[i].side.addEventListener("change", () => {
        symState[i].g_sym = "";
        refreshSymBtn("g", i);
      });
    }
    if (score && editInputs[i].code) {
      editInputs[i].code.addEventListener("input", () => {
        const cell = document.getElementById("ep" + i);
        if (cell) cell.textContent = scorePoints(editInputs[i].code.value);
      });
    }
  });
  $("editNote").textContent = pre
    ? "自选模式：在这里先填好每个点的代码与特征；C/D/E/G/H 栏点" +
      "符号按钮可开符号盘按图形选符号（选中自动回填对应文字），" +
      "点上面的「生成地图」就按这张表出图；留空 / 自动 = 按吸附到的地物自动填写。"
    : "生成后可直接改这张表（代码、特征、F 尺寸、方位，或点符号按钮" +
      "从符号盘里选图形符号），点下面的按钮重新出图：" +
      "点位位置不变，只改说明表与说明文件，约一分钟。";
  $("applyEdits").style.display = pre ? "none" : "block";
  $("editCard").style.display = "block";
}
function collectRows() {
  return currentRows.map((r, i) => {
    const inp = editInputs[i] || {};
    const st = symState[i] || {};
    return {
      code: inp.code ? (parseInt(inp.code.value, 10) || null) : null,
      desc: inp.desc ? inp.desc.value.trim() : (r.desc || ""),
      c: (st.c === undefined ? null : st.c),
      side: inp.side ? inp.side.value : "auto",
      c_sym: st.c_sym || "", d_sym: st.d_sym || "",
      e_sym: st.e_sym || "", g_sym: st.g_sym || "", h_sym: st.h_sym || "",
      e: st.e || "", f: inp.f ? inp.f.value.trim() : "",
      g: st.g || "", h: st.h || ""
    };
  });
}
function syncPreTable() {
  if (userPts.length === 0) {
    if (tableSource === "pre") {
      $("editCard").style.display = "none";
      tableSource = null; currentRows = null; preEdits = null;
    }
    return;
  }
  if (tableSource === "pre" && currentRows) preEdits = collectRows();
  tableMode = $("mode").value;
  const code0 = (tableMode === "score") ? 111 : 101;
  const rows = [{ n: "S", code: null, desc: "", c: null, side: "auto", leg: null }];
  userPts.forEach((p, i) => rows.push(
    { n: i + 1, code: code0 + i, desc: "", c: null,
      side: "auto", leg: null }));
  rows.push({ n: "F", code: null, desc: "", c: null, side: "auto", leg: null });
  if (preEdits) rows.forEach((r, i) => { if (preEdits[i]) Object.assign(r, preEdits[i]); });
  buildEditTable(rows, null, "pre");
}
function showResult(s, job) {
  $("preview").src = s.png + "?t=" + Date.now();
  $("dlPng").href = s.png; $("dlPdf").href = s.pdf; $("dlTxt").href = s.txt;
  if (s.descPng) {
    $("dlDescPng").href = s.descPng; $("dlDescPdf").href = s.descPdf;
    $("dlDescPng").style.display = ""; $("dlDescPdf").style.display = "";
  } else {
    $("dlDescPng").style.display = "none";
    $("dlDescPdf").style.display = "none";
  }
  if (s.courseXml) {
    $("dlCourseXml").href = s.courseXml;
    $("dlCourseXml").style.display = "";
  } else {
    $("dlCourseXml").style.display = "none";
  }
  if (s.omap) {
    $("dlOmap").href = s.omap;
    $("dlOmap").style.display = "";
  } else {
    $("dlOmap").style.display = "none";
  }
  if (s.auditTxt) {
    $("dlAudit").href = s.auditTxt;
    $("dlAudit").style.display = "";
  } else {
    $("dlAudit").style.display = "none";
  }
  if (s.surveyTxt) {
    $("dlSurvey").href = s.surveyTxt;
    $("dlSurvey").style.display = "";
    $("dlSurveyJson").href = s.surveyJson;
    $("dlSurveyJson").style.display = "";
  } else {
    $("dlSurvey").style.display = "none";
    $("dlSurveyJson").style.display = "none";
  }
  if (s.surveyTable) {
    $("dlSurveyTable").href = s.surveyTable;
    $("dlSurveyTable").style.display = "";
  } else {
    $("dlSurveyTable").style.display = "none";
  }
  if (s.mapqcTxt) {
    $("dlMapqc").href = s.mapqcTxt;
    $("dlMapqc").style.display = "";
    if (s.mapqcJson) {
      $("dlMapqcJson").href = s.mapqcJson;
      $("dlMapqcJson").style.display = "";
    } else {
      $("dlMapqcJson").style.display = "none";
    }
  } else {
    $("dlMapqc").style.display = "none";
    $("dlMapqcJson").style.display = "none";
  }
  if (s.diagCanopy) {
    $("dlDiagCanopy").href = s.diagCanopy;
    $("dlDiagCanopy").style.display = "";
    $("dlDiagPass").href = s.diagPass;
    $("dlDiagPass").style.display = "";
  } else {
    $("dlDiagCanopy").style.display = "none";
    $("dlDiagPass").style.display = "none";
  }
  const ab = $("auditBox");
  if (Array.isArray(s.audit)) {
    ab.style.display = "block";
    if (s.audit.length === 0) {
      ab.innerHTML = "<b>一致性检查：未发现问题</b>";
    } else {
      const sevColor = { "错误": "#c0392b", "警告": "#b7791f", "提示": "#666" };
      let h = "<b>一致性检查报告</b>（" + s.audit.length + " 项，仅提示，不影响出图）";
      h += s.audit.map(w =>
        '<div style="color:' + (sevColor[w.severity] || "#333") +
        '">【' + w.severity + "】" +
        String(w.message).replace(/</g, "&lt;") + "</div>").join("");
      ab.innerHTML = h;
    }
  } else {
    ab.style.display = "none";
    ab.innerHTML = "";
  }
  $("result").style.display = "block";
  $("status").textContent = s.message || "生成完成";
  tableMode = s.mode || "normal";
  if (s.rows) buildEditTable(s.rows, job, "post");
}
async function pollJob(job) {
  const t0 = Date.now();
  while (true) {
    await new Promise(res => setTimeout(res, 3000));
    const s = await (await fetch("/status/" + job)).json();
    const secs = Math.round((Date.now() - t0) / 1000);
    if (s.state === "running") {
      $("status").textContent = "正在拉取数据并生成地图…已用 " + secs + " 秒";
    } else if (s.state === "done") {
      showResult(s, job);
      return true;
    } else {
      $("status").textContent = "生成失败：" + (s.error || "未知错误");
      return false;
    }
  }
}
$("applyEdits").onclick = async () => {
  if (!currentRows) return;
  const rows = collectRows();
  $("applyEdits").disabled = true;
  $("status").textContent = "已提交修改，正在重新出图…";
  try {
    const r = await fetch("/apply-edits", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job: currentJob, rows }) });
    const data = await r.json();
    if (!data.ok) throw new Error(data.error || "提交失败");
    await pollJob(data.job);
  } catch (e) {
    $("status").textContent = "请求出错：" + e.message;
  }
  $("applyEdits").disabled = false;
};

$("go").onclick = async () => {
  const c = map.getCenter();
  const body = {
    lat: c.lat.toFixed(6), lon: c.lng.toFixed(6),
    name: $("name").value.trim() || lastName,
    scale: $("scale").value,
    extentW: Math.round(boxW),
    extentH: Math.round(boxH),
    interval: $("interval").value, style: $("style").value,
    mode: $("mode").value,
    timeLimit: $("timeLimit").value ? parseInt($("timeLimit").value, 10) : null,
    declination: $("declination").value === ""
      ? null : parseFloat($("declination").value),
    northColor: $("northColor").value,
    northWidth: parseFloat($("northWidth").value) || 0.40,
    northSpacing: $("northSpacing").value === ""
      ? null : parseFloat($("northSpacing").value),
    points: userPts,
    startPt: startPt,
    finishPt: finishPt,
    descRows: (tableSource === "pre" && currentRows)
      ? collectRows() : null
  };
  $("go").disabled = true;
  $("result").style.display = "none";
  $("status").textContent = "已提交，正在生成…";
  try {
    const r = await fetch("/generate", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    const data = await r.json();
    if (!data.ok) throw new Error(data.error || "提交失败");
    $("editCard").style.display = "none";
    const okGen = await pollJob(data.job);
    if (okGen && (userPts.length || startPt || finishPt)) {
      freshStartPending = true;
      $("status").textContent +=
        " 下一次在地图上点选会自动清掉旧点，从 1 号开始新路线。";
    }
  } catch (e) {
    $("status").textContent = "请求出错：" + e.message;
  }
  $("go").disabled = false;
};
</script>
</body>
</html>
"""


JOBS = {}


def run_generation(job_id, req):
    try:
        _missing_now, _ = _probe_deps()
        if _missing_now:
            raise RuntimeError(_missing_deps_message(_missing_now))
        cmd = [sys.executable, str(BASE / "orienteering_map.py")]
        if req.get("lat") and req.get("lon"):
            cmd += ["--lat", str(req["lat"]), "--lon", str(req["lon"])]
        elif req.get("place"):
            cmd += ["--place", str(req["place"])]
        else:
            raise ValueError("缺少地点")
        if req.get("name"):
            cmd += ["--name", str(req["name"])[:60]]
        if req.get("extentW") and req.get("extentH"):
            cmd += ["--extent-w", str(float(req["extentW"])),
                    "--extent-h", str(float(req["extentH"]))]
        if req.get("startPt"):
            _sp = req["startPt"]
            cmd += ["--start-pt",
                    f"{float(_sp['lat']):.6f},{float(_sp['lon']):.6f}"]
        if req.get("finishPt"):
            _fp = req["finishPt"]
            cmd += ["--finish-pt",
                    f"{float(_fp['lat']):.6f},{float(_fp['lon']):.6f}"]
        if req.get("points"):
            pts = ";".join(f"{float(p['lat']):.6f},{float(p['lon']):.6f}"
                           for p in req["points"])
            cmd += ["--points", pts]
        else:
            cmd += ["--no-course"]
        if req.get("descJson"):
            cmd += ["--desc-json", str(req["descJson"])]
        if req.get("mode") == "score":
            cmd += ["--mode", "score"]
            if req.get("timeLimit"):
                cmd += ["--time-limit", str(int(req["timeLimit"]))]
        # 图框旋转已取消（v6.17）：旧客户端若仍传 rotate，忽略并
        # 在完成消息里注明（见下方 done_msg 处理）。
        # 磁偏角与磁北线样式（v6.18）：declination 为空 = 自动
        if req.get("declination") is not None:
            cmd += ["--declination", str(float(req["declination"]))]
        if req.get("northColor"):
            cmd += ["--north-color", str(req["northColor"])]
        if req.get("northWidth"):
            cmd += ["--north-width", str(float(req["northWidth"]))]
        if req.get("northSpacing"):
            cmd += ["--north-spacing", str(float(req["northSpacing"]))]
        cmd += ["--scale", str(int(req.get("scale", 7500))),
                "--controls", str(int(req.get("controls", 8))),
                "--interval", str(float(req.get("interval", 5))),
                "--style", str(req.get("style", "auto")),
                "--seed", str(int(req.get("seed", 42)))]
        # v6.57：超时 900→7200 s——落地判级链后 QE 标准帧全量
        # 渲染实测约 55 分钟（慢机器/冷缓存更久），900 s 会在
        # 出图前误杀子进程（2026-12-03 发布验收两轮实测撞限）；
        # 页面有已用时显示，长作业可等待，7200 s 只兜真挂死。
        p = subprocess.run(cmd, cwd=str(BASE), capture_output=True,
                           text=True, timeout=7200)
        out = p.stdout or ""
        m = re.search(r"完成：(\S+)\.png", out)
        if p.returncode != 0 or not m:
            tail = (out + "\n" + (p.stderr or "")).strip().splitlines()
            _last = tail[-1] if tail else "生成失败"
            if "ModuleNotFoundError" in _last or "No module named" in _last:
                # 引擎子进程仍报缺模块（预检漏网时兜底）：改写为中文提示
                _mm = re.search(r"No module named '([^']+)'", _last)
                _mod = _mm.group(1) if _mm else "未知组件"
                raise RuntimeError(_missing_deps_message([_mod]))
            raise RuntimeError(_last)
        base = m.group(1)

        def rel(path):
            pp = Path(path)
            if not pp.is_absolute():
                pp = BASE / pp
            return "/files/" + str(pp.relative_to(BASE)).replace("\\", "/")

        info = re.search(r"直线总长约 (\d+) m", out)
        fontm = re.search(r"中文字体：(.+)", out)
        font_note = ""
        if fontm:
            font_note = f"（字体 {fontm.group(1).strip()}）"
        elif "未找到中文字体" in out:
            font_note = "（警告：未找到中文字体，中文可能显示为方框）"
        rows = None
        tmode, score_total = "normal", None
        try:
            tp = Path(f"{base}-table.json")
            if not tp.is_absolute():
                tp = BASE / tp
            tdata = json.loads(tp.read_text(encoding="utf-8"))
            rows = tdata.get("rows") or None
            tmode = tdata.get("mode") or "normal"
            if tmode == "score" and rows:
                score_total = sum(r.get("points") or 0 for r in rows)
        except Exception:
            rows = None
        job = {"state": "done", "png": rel(f"{base}.png"),
               "pdf": rel(f"{base}.pdf"),
               "txt": rel(f"{base}-controls.txt")}
        _dp = Path(f"{base}-descriptions.png")
        if not _dp.is_absolute():
            _dp = BASE / _dp
        if _dp.exists():
            job["descPng"] = rel(f"{base}-descriptions.png")
            job["descPdf"] = rel(f"{base}-descriptions.pdf")
        _xp = Path(f"{base}-course.xml")
        if not _xp.is_absolute():
            _xp = BASE / _xp
        if _xp.exists():
            job["courseXml"] = rel(f"{base}-course.xml")
        _op = Path(f"{base}.omap")
        if not _op.is_absolute():
            _op = BASE / _op
        if _op.exists():
            job["omap"] = rel(f"{base}.omap")
        _ap = Path(f"{base}-audit.txt")
        if not _ap.is_absolute():
            _ap = BASE / _ap
        _sv = Path(f"{base}-survey.txt")
        if not _sv.is_absolute():
            _sv = BASE / _sv
        if _sv.exists():
            job["surveyTxt"] = rel(f"{base}-survey.txt")
            job["surveyJson"] = rel(f"{base}-survey.json")
        _stb = Path(f"{base}-survey-table.html")
        if not _stb.is_absolute():
            _stb = BASE / _stb
        if _stb.exists():
            job["surveyTable"] = rel(f"{base}-survey-table.html")
        _qp = Path(f"{base}-mapqc.txt")
        if not _qp.is_absolute():
            _qp = BASE / _qp
        if _qp.exists():
            job["mapqcTxt"] = rel(f"{base}-mapqc.txt")
            job["mapqcJson"] = rel(f"{base}-mapqc.json")
        _dg1 = Path(f"{base}-diag-canopy.png")
        if not _dg1.is_absolute():
            _dg1 = BASE / _dg1
        if _dg1.exists():
            job["diagCanopy"] = rel(f"{base}-diag-canopy.png")
            job["diagPass"] = rel(f"{base}-diag-passability.png")
        if _ap.exists():
            job["auditTxt"] = rel(f"{base}-audit.txt")
            try:
                _aj = Path(f"{base}-audit.json")
                if not _aj.is_absolute():
                    _aj = BASE / _aj
                job["audit"] = json.loads(
                    _aj.read_text(encoding="utf-8")).get("warnings", [])
            except Exception:
                job["audit"] = []
        if tmode == "score" and rows:
            done_msg = (f"生成完成：积分赛共 {score_total} 分"
                        f"（{sum(1 for r in rows if isinstance(r.get('n'), int))}"
                        " 个检查点）")
        else:
            done_msg = ("生成完成（无路线底图）" if rows is None
                        else "生成完成" + (f"：路线全长约 {info.group(1)} 米"
                                           if info else ""))
        if req.get("rotate"):
            done_msg += "（注意：图框旋转已取消，本次按北上出图）"
        JOBS[job_id] = {**job,
                        "rows": rows, "params": req, "mode": tmode,
                        "message": done_msg + font_note}
    except Exception as e:
        JOBS[job_id] = {"state": "error", "error": str(e)}


PAGE = PAGE.replace("__ENGINE_VERSION__", ENGINE_VERSION)

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/status/"):
            job = JOBS.get(self.path[len("/status/"):].strip())
            self._json(job or {"state": "error", "error": "任务不存在"})
        elif self.path.startswith("/geocode"):
            from urllib.parse import urlparse, parse_qs
            q = (parse_qs(urlparse(self.path).query).get("q") or [""])[0]
            try:
                import requests as _rq
                r = _rq.get("https://nominatim.openstreetmap.org/search",
                            params={"q": q, "format": "json", "limit": 1},
                            headers={"User-Agent": "orienteering-map-maker/1.0"},
                            timeout=30)
                self._json(r.json())
            except Exception as e:
                self._json({"error": str(e)})
        elif self.path.startswith("/declination"):
            # 磁偏角自动值（WMM2025 离线计算）：前端按图心查询展示
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            try:
                import declination as _dm
                _lat = float((qs.get("lat") or ["0"])[0])
                _lon = float((qs.get("lon") or ["0"])[0])
                self._json({"ok": True,
                            "decl": _dm.magnetic_declination(_lat, _lon)})
            except Exception as e:
                self._json({"ok": False, "error": str(e)})
        elif self.path in ("/", "/index.html"):
            self._send(200, _page_html().encode("utf-8"), "text/html; charset=utf-8")
        elif self.path.startswith("/files/"):
            # 路径须先 URL 解码：中文标题的产物文件名在请求里是
            # 百分号编码，不解码会把 %XX 当成文件名而 404（v6.17
            # 净室实测发现，旧版同病）；解码后仍有 resolve +
            # BASE 前缀校验兜底，目录穿越进不来。
            from urllib.parse import unquote as _unq
            rel = _unq(self.path[len("/files/"):])
            fp = (BASE / rel).resolve()
            if fp.is_file() and str(fp).startswith(str(BASE)):
                ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
                self._send(200, fp.read_bytes(), ctype)
            else:
                self._send(404, b"not found", "text/plain")
        elif self.path.startswith("/static/"):
            # 本地内置静态资源（MapLibre 库文件，随包附带，不走 CDN）；
            # resolve + static 目录前缀校验，防目录穿越。
            fp = (BASE / "static" /
                  self.path[len("/static/"):]).resolve()
            static_root = (BASE / "static").resolve()
            if fp.is_file() and str(fp).startswith(str(static_root)):
                ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
                self._send(200, fp.read_bytes(), ctype)
            else:
                self._send(404, b"not found", "text/plain")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path == "/apply-edits":
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                src_job = JOBS.get(str(body.get("job", "")))
                if (not src_job or src_job.get("state") != "done"
                        or not src_job.get("params")):
                    self._json({"ok": False, "error": "原任务不存在或未完成"})
                    return
                rows = body.get("rows")
                if not isinstance(rows, list) or not rows:
                    self._json({"ok": False, "error": "缺少表格数据"})
                    return
                import threading, uuid
                job_id = uuid.uuid4().hex[:12]
                edits = BASE / "output" / f"edits-{job_id}.json"
                edits.parent.mkdir(parents=True, exist_ok=True)
                edits.write_text(json.dumps({"rows": rows},
                                            ensure_ascii=False),
                                 encoding="utf-8")
                req = dict(src_job["params"])
                req["descJson"] = str(edits)
                JOBS[job_id] = {"state": "running"}
                threading.Thread(target=run_generation, args=(job_id, req),
                                 daemon=True).start()
                self._json({"ok": True, "job": job_id})
            except Exception as e:
                self._json({"ok": False, "error": str(e)})
            return
        if self.path != "/generate":
            self._send(404, b"not found", "text/plain")
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            import threading, uuid
            job_id = uuid.uuid4().hex[:12]
            JOBS[job_id] = {"state": "running"}
            if isinstance(req.get("descRows"), list) and req["descRows"]:
                edits = BASE / "output" / f"edits-{job_id}.json"
                edits.parent.mkdir(parents=True, exist_ok=True)
                edits.write_text(json.dumps(
                    {"rows": req["descRows"]}, ensure_ascii=False),
                    encoding="utf-8")
                req["descJson"] = str(edits)
            threading.Thread(target=run_generation, args=(job_id, req),
                             daemon=True).start()
            self._json({"ok": True, "job": job_id})
        except Exception as e:
            self._json({"ok": False, "error": str(e)})

    def _send(self, code, data, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj):
        self._send(200, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")


if __name__ == "__main__":
    # 端口被别的程序占用时自动顺延
    server = None
    port = PORT
    for cand in range(PORT, PORT + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", cand), Handler)
            port = cand
            break
        except OSError:
            continue
    if server is None:
        print(f"{PORT} 起的端口都被占用了，请先关掉其他本地服务器再试。")
        raise SystemExit(1)
    url = f"http://127.0.0.1:{port}"
    print("=" * 52)
    print(f"定向地图生成器 {ENGINE_VERSION}已启动：{url}")
    print(f"看到上面这行 {ENGINE_VERSION} 字样，说明运行的是新版程序。")
    if DEP_MISSING:
        print(f"⚠️ 缺少必需组件：{'、'.join(DEP_MISSING)}——生成会被拦截并提示，"
              "请用 start_webui.bat 重启以自动补装。")
    if DEP_OPTIONAL_MISSING:
        print(f"提示：可选组件 {'、'.join(DEP_OPTIONAL_MISSING)} 未安装"
              "（只影响自备 LAS 目录现算，正常出图不受影响）。")
    print("（左侧是地图、右侧是参数面板，才是本程序的界面）")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    server.serve_forever()
